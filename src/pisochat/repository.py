"""Acceso a datos. La búsqueda es SQL parametrizado, construido solo desde `SearchFilters`.

`ListingRepository` es la interfaz; `SQLiteRepository` es la implementación del
prototipo. Para producción se puede escribir otra (PostgreSQL, el buscador interno del
portal…) con la misma interfaz sin tocar el resto.
"""
from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional, Protocol

from .schema import BOOL_FILTROS, Listing, SearchFilters
from .vago import ANOMALO

_LISTING_BOOLS = (*BOOL_FILTROS, "duplex", "estudio")
_SQL_TYPES = {int: "INTEGER", float: "REAL", str: "TEXT", bool: "INTEGER"}


def _create_table() -> str:
    cols = []
    for name, field in Listing.model_fields.items():
        ann = field.annotation
        base = next((t for t in _SQL_TYPES if ann is t or t in getattr(ann, "__args__", ())), str)
        cols.append(f"{name} {_SQL_TYPES[base]}")
    return (f"CREATE TABLE IF NOT EXISTS listings ({', '.join(cols)}, "
            "PRIMARY KEY (source, external_id));")


_SCHEMA = _create_table() + """
CREATE INDEX IF NOT EXISTS idx_precio ON listings (precio);
CREATE INDEX IF NOT EXISTS idx_distrito ON listings (distrito);
CREATE INDEX IF NOT EXISTS idx_barrio ON listings (barrio);
-- Vista con indicadores por barrio (la usa la herramienta de estadísticas de zona)
CREATE VIEW IF NOT EXISTS v_resumen_barrio AS
SELECT distrito, barrio,
       COUNT(*)                          AS anuncios,
       ROUND(AVG(precio))                AS precio_medio,
       ROUND(AVG(precio_m2))             AS eur_m2_medio,
       ROUND(AVG(superficie_m2))         AS superficie_media,
       ROUND(100.0 * AVG(ascensor), 1)   AS pct_ascensor,
       ROUND(100.0 * AVG(terraza), 1)    AS pct_terraza,
       ROUND(AVG(dist_metro_km) * 1000)  AS metro_medio_m
FROM listings
GROUP BY distrito, barrio;
"""

# Ordenaciones permitidas: el orden se elige de esta lista cerrada, nunca con texto del usuario.
_ORDER = {
    "mejor_precio": "COALESCE(precio_rel_modelo, precio_rel_barrio) ASC, precio ASC",
    "precio_asc": "precio ASC, superficie_m2 DESC",
    "precio_desc": "precio DESC",
    "superficie_desc": "superficie_m2 DESC, precio ASC",
    "precio_m2_asc": "precio_m2 ASC",
    "metro_cerca": "dist_metro_km ASC, precio ASC",
    "recientes": "periodo DESC, precio ASC",
}


@dataclass
class SearchResult:
    total: int
    items: list[Listing]


@dataclass
class ResumenZona:
    anuncios: int
    mediana_precio: float
    mediana_eur_m2: float
    p10_eur_m2: float
    p90_eur_m2: float
    mediana_superficie: float
    pct_ascensor: float
    pct_terraza: float
    barrios: list[dict]  # filas de v_resumen_barrio, de más caro a más barato


class ListingRepository(Protocol):
    def search(self, f: SearchFilters, limit: int = 10, offset: int = 0) -> SearchResult: ...
    def count(self, f: SearchFilters) -> int: ...


def build_where(f: SearchFilters) -> tuple[str, list]:
    """Traduce los filtros a una cláusula WHERE con parámetros `?`."""
    clauses: list[str] = []
    params: list = []

    loc: list[str] = []
    for col, values in (("distrito", f.distritos), ("barrio", f.barrios)):
        if values:
            loc.append(f"{col} IN ({','.join('?' * len(values))})")
            params += values
    if loc:
        clauses.append("(" + " OR ".join(loc) + ")")

    for col, op, val in (
        ("precio", ">=", f.precio_min), ("precio", "<=", f.precio_max),
        # «chollo» usa el modelo; si no hay modelo entrenado, la mediana del barrio
        ("COALESCE(precio_rel_modelo, precio_rel_barrio)", "<=", f.precio_rel_max),
        ("habitaciones", ">=", f.habitaciones_min), ("habitaciones", "<=", f.habitaciones_max),
        ("banos", ">=", f.banos_min),
        ("superficie_m2", ">=", f.superficie_min), ("superficie_m2", "<=", f.superficie_max),
        ("planta", ">=", f.planta_min), ("planta", "<=", f.planta_max),
        ("anio_construccion", ">=", f.anio_min), ("anio_construccion", "<=", f.anio_max),
        ("dist_metro_km", "<=", f.dist_metro_max_km),
        ("dist_centro_km", "<=", f.dist_centro_max_km),
    ):
        if val is not None:
            clauses.append(f"{col} {op} ?")
            params.append(val)

    if f.estados:
        clauses.append(f"estado IN ({','.join('?' * len(f.estados))})")
        params += f.estados

    for col in BOOL_FILTROS:
        val = getattr(f, col)
        if val is not None:
            clauses.append(f"{col} = ?")
            params.append(int(val))

    if not f.incluir_anomalos:  # precios anómalos ocultos salvo que se pidan
        clauses.append("(precio_rel_modelo IS NULL OR precio_rel_modelo >= ?)")
        params.append(ANOMALO)
    return (" AND ".join(clauses) or "1=1"), params


class SQLiteRepository:
    def __init__(self, path: str | Path = "data/pisos.db"):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: Streamlit ejecuta en hilos distintos.
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        # Si la base es de una versión anterior (otras columnas), se borra y se vuelve a cargar.
        cols = {r["name"] for r in self.conn.execute("PRAGMA table_info(listings)")}
        if cols and cols != set(Listing.model_fields):
            self.conn.executescript("DROP VIEW IF EXISTS v_resumen_barrio; DROP TABLE listings;")
        self.conn.executescript(_SCHEMA)

    def replace_source(self, source: str, listings: Iterable[Listing]) -> int:
        """Sustituye todos los anuncios de una fuente (estrategia «snapshot»)."""
        cols = list(Listing.model_fields)
        rows = []
        for l in listings:
            d = l.model_dump()
            for c in _LISTING_BOOLS:
                d[c] = int(d[c])
            rows.append(d)
        sql = (f"INSERT OR REPLACE INTO listings ({','.join(cols)}) "
               f"VALUES ({','.join(':' + c for c in cols)})")
        with self.conn:
            self.conn.execute("DELETE FROM listings WHERE source = ?", (source,))
            self.conn.executemany(sql, rows)
        return len(rows)

    def total(self) -> int:
        return self.conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0]

    def count(self, f: SearchFilters) -> int:
        where, params = build_where(f)
        return self.conn.execute(f"SELECT COUNT(*) FROM listings WHERE {where}", params).fetchone()[0]

    def search(self, f: SearchFilters, limit: int = 10, offset: int = 0) -> SearchResult:
        where, params = build_where(f)
        total = self.count(f)
        cur = self.conn.execute(
            f"SELECT * FROM listings WHERE {where} ORDER BY {_ORDER[f.orden]} LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        items = []
        for r in cur.fetchall():
            d = dict(r)
            for c in _LISTING_BOOLS:
                d[c] = bool(d[c])
            items.append(Listing(**d))
        return SearchResult(total=total, items=items)

    def resumen_zona(self, f: SearchFilters) -> Optional[ResumenZona]:
        """Indicadores de mercado de una zona (usa los filtros de ubicación de `f`)."""
        # Indicadores del mercado completo de la zona (también los anómalos)
        zona = SearchFilters(distritos=f.distritos, barrios=f.barrios, incluir_anomalos=True)
        where, params = build_where(zona)
        rows = self.conn.execute(
            f"SELECT precio, precio_m2, superficie_m2, ascensor, terraza FROM listings WHERE {where}",
            params).fetchall()
        if not rows:
            return None
        eur_m2 = sorted(r["precio_m2"] for r in rows)
        q = lambda xs, p: xs[min(len(xs) - 1, int(p * len(xs)))]  # noqa: E731
        bw, bp = build_where(zona)
        barrios = [dict(r) for r in self.conn.execute(
            f"SELECT * FROM v_resumen_barrio WHERE {bw} ORDER BY eur_m2_medio DESC", bp)]
        return ResumenZona(
            anuncios=len(rows), mediana_precio=statistics.median(r["precio"] for r in rows),
            mediana_eur_m2=statistics.median(eur_m2), p10_eur_m2=q(eur_m2, 0.1),
            p90_eur_m2=q(eur_m2, 0.9),
            mediana_superficie=statistics.median(r["superficie_m2"] for r in rows),
            pct_ascensor=100 * sum(r["ascensor"] for r in rows) / len(rows),
            pct_terraza=100 * sum(r["terraza"] for r in rows) / len(rows), barrios=barrios)
