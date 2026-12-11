"""Fuente de datos reales: idealista18 (venta, Madrid capital, 2018).

Lee el CSV limpio que genera `scripts/preparar_idealista18.py` y lo convierte en `Listing`.
Además calcula `precio_rel_barrio` = €/m² del piso ÷ mediana de €/m² de su barrio, que
permite filtrar por «barato para la zona».

Datos: paquete idealista18 (Rey-Blanco, Arbués, López y Páez), licencia ODbL 1.0.
"""
from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pandas as pd

from ..schema import Listing
from .base import ListingSource

DATA = Path(__file__).resolve().parents[3] / "data"
DEFAULT_CSV = DATA / "idealista18_madrid_venta.csv"
DEFAULT_OOF = DATA / "precio_estimado_oof.csv"  # lo genera scripts/entrenar_modelo_precio.py
_BOOLS = ("exterior", "ascensor", "terraza", "garaje", "aire_acondicionado", "piscina",
          "portero", "jardin", "trastero", "atico", "duplex", "estudio")


def _titulo(r) -> str:
    tipo = "Estudio" if r.estudio else "Ático" if r.atico else "Dúplex" if r.duplex else "Piso"
    return f"{tipo} en {r.barrio}, {r.distrito}"


class IdealistaSource(ListingSource):
    name = "idealista18"

    def __init__(self, path: str | Path = DEFAULT_CSV, estimaciones: str | Path = DEFAULT_OOF):
        self.path = Path(path)
        self.estimaciones = Path(estimaciones)

    def load(self) -> pd.DataFrame:
        if not self.path.exists():
            raise FileNotFoundError(
                f"No encuentro {self.path}. Ejecuta antes: python scripts/preparar_idealista18.py")
        df = pd.read_csv(self.path)
        df["precio_rel_barrio"] = (
            df["precio_m2"] / df.groupby("barrio")["precio_m2"].transform("median")).round(3)
        if self.estimaciones.exists():  # precio estimado por el modelo, fuera de muestra
            est = pd.read_csv(self.estimaciones)
            df = df.merge(est, on="external_id", how="left")
            df["precio_rel_modelo"] = (df["precio"] / df["precio_estimado"]).round(3)
        else:
            df["precio_estimado"] = float("nan")
            df["precio_rel_modelo"] = float("nan")
        return df

    def fetch(self) -> Iterator[Listing]:
        df = self.load()
        for r in df.itertuples(index=False):
            yield Listing(
                source=self.name, external_id=str(r.external_id), titulo=_titulo(r),
                distrito=r.distrito, barrio=r.barrio, lat=r.lat, lon=r.lon,
                precio=int(r.precio), precio_m2=float(r.precio_m2),
                precio_rel_barrio=float(r.precio_rel_barrio),
                superficie_m2=int(r.superficie_m2), habitaciones=int(r.habitaciones),
                banos=int(r.banos),
                planta=None if pd.isna(r.planta) else int(r.planta),
                anio_construccion=None if pd.isna(r.anio_construccion) else int(r.anio_construccion),
                estado=r.estado, dist_centro_km=float(r.dist_centro_km),
                dist_metro_km=float(r.dist_metro_km), periodo=int(r.periodo),
                precio_estimado=None if pd.isna(r.precio_estimado) else float(r.precio_estimado),
                precio_rel_modelo=None if pd.isna(r.precio_rel_modelo) else float(r.precio_rel_modelo),
                **{b: bool(getattr(r, b)) for b in _BOOLS},
            )
