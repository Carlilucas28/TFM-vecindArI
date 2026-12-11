"""Fuente genérica desde CSV: la forma más rápida de enchufar datos reales.

Uso (ejemplo): un CSV propio o un dataset descargado, con columnas con otros nombres.

    CsvSource(
        "data/mi_dataset.csv",
        source_name="mi_dataset",
        operacion="alquiler",
        column_map={"precio": "price", "superficie_m2": "size", "habitaciones": "rooms",
                    "banos": "bathrooms", "municipio": "municipality", "url": "url",
                    "lat": "latitude", "lon": "longitude", "zona": "zona"},
    )

`column_map` va de nombre del campo de `Listing` -> nombre de columna en el CSV.
Los campos booleanos aceptan 1/0, true/false, si/no.
"""
from __future__ import annotations

from typing import Iterator, Optional

import pandas as pd

from ..geo import MUNICIPIOS
from ..schema import Listing, Operacion
from .base import ListingSource

_REQUIRED = ("precio", "superficie_m2", "habitaciones", "banos", "municipio", "url")
_BOOLS = ("ascensor", "terraza", "garaje", "amueblado", "mascotas")


def _to_bool(v) -> bool:
    if pd.isna(v):
        return False
    return str(v).strip().lower() in {"1", "true", "si", "sí", "yes", "y", "t"}


class CsvSource(ListingSource):
    def __init__(self, path: str, source_name: str, column_map: dict[str, str],
                 operacion: Operacion = "alquiler", sep: str = ","):
        missing = [c for c in _REQUIRED if c not in column_map]
        if missing:
            raise ValueError(f"column_map debe incluir: {missing}")
        self.path, self.name, self.map, self.operacion, self.sep = (
            path, source_name, column_map, operacion, sep)

    def _get(self, row, field: str, default=None):
        col: Optional[str] = self.map.get(field)
        if col is None or col not in row or pd.isna(row[col]):
            return default
        return row[col]

    def fetch(self) -> Iterator[Listing]:
        df = pd.read_csv(self.path, sep=self.sep)
        for idx, row in df.iterrows():
            try:
                municipio = str(self._get(row, "municipio"))
                place = MUNICIPIOS.get(municipio)
                zona = self._get(row, "zona") or (place.zona if place else "desconocida")
                titulo = self._get(row, "titulo") or f"Vivienda en {municipio}"
                yield Listing(
                    source=self.name,
                    external_id=str(self._get(row, "external_id", idx)),
                    operacion=self.operacion,
                    titulo=str(titulo),
                    municipio=municipio,
                    distrito=self._get(row, "distrito"),
                    zona=str(zona),
                    lat=self._get(row, "lat"),
                    lon=self._get(row, "lon"),
                    precio=int(float(self._get(row, "precio"))),
                    superficie_m2=int(float(self._get(row, "superficie_m2"))),
                    habitaciones=int(float(self._get(row, "habitaciones"))),
                    banos=int(float(self._get(row, "banos"))),
                    planta=self._get(row, "planta"),
                    descripcion=str(self._get(row, "descripcion", "")),
                    url=str(self._get(row, "url")),
                    foto_url=self._get(row, "foto_url"),
                    **{b: _to_bool(self._get(row, b, False)) for b in _BOOLS},
                )
            except (TypeError, ValueError):
                continue  # fila con datos inválidos: se omite
