"""Modelo de precio: variables de entrada, predicción y explicación.

El modelo (LightGBM entrenado con `scripts/entrenar_modelo_precio.py`) estima el precio de
venta de un piso a partir de sus características y su ubicación. Se usa en dos sitios:

  1. Al cargar los anuncios: cada piso guarda su `precio_estimado` (predicción fuera de
     muestra, de validación cruzada) y `precio_rel_modelo` = precio ÷ precio_estimado.
     «Chollo» significa entonces «al menos un 15 % por debajo de lo que el modelo estima
     para un piso con esas características», no solo «más barato que la media del barrio».
  2. En el chat, como herramienta: «¿cuánto debería costar un piso de 80 m² en Tetuán?» o
     «¿está caro el piso 3?». La explicación usa contribuciones SHAP (TreeSHAP), que
     LightGBM calcula de forma nativa con `pred_contrib=True`.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import gzip
import json

import lightgbm as lgb
import numpy as np
import pandas as pd

MODELS = Path(__file__).resolve().parents[2] / "models"
MODEL_PATH = MODELS / "modelo_precio.txt.gz"   # formato nativo de LightGBM (portable)
META_PATH = MODELS / "modelo_precio_meta.json"  # categorías, valores típicos por zona, métricas

NUMERICAS = ["superficie_m2", "habitaciones", "banos", "planta", "anio_construccion",
             "calidad_catastral", "dist_centro_km", "dist_metro_km", "dist_castellana_km",
             "lat", "lon"]
BOOLEANAS = ["exterior", "ascensor", "terraza", "garaje", "aire_acondicionado", "piscina",
             "portero", "jardin", "trastero", "atico", "duplex", "estudio"]
CATEGORICAS = ["estado", "barrio", "distrito"]
FEATURES = NUMERICAS + BOOLEANAS + CATEGORICAS

# Nombres legibles para explicar el precio en el chat
ETIQUETAS = {
    "superficie_m2": "la superficie", "habitaciones": "el nº de habitaciones",
    "banos": "el nº de baños", "planta": "la planta", "anio_construccion": "el año de construcción",
    "calidad_catastral": "la calidad constructiva (catastro)",
    "dist_centro_km": "la distancia al centro", "dist_metro_km": "la distancia al metro",
    "dist_castellana_km": "la distancia a la Castellana", "lat": "la ubicación exacta",
    "lon": "la ubicación exacta", "exterior": "ser exterior/interior", "ascensor": "el ascensor",
    "terraza": "la terraza", "garaje": "el garaje", "aire_acondicionado": "el aire acondicionado",
    "piscina": "la piscina", "portero": "el portero", "jardin": "el jardín",
    "trastero": "el trastero", "atico": "ser ático", "duplex": "ser dúplex",
    "estudio": "ser estudio", "estado": "el estado de conservación", "barrio": "el barrio",
    "distrito": "el distrito",
}


def preparar_X(df: pd.DataFrame, categorias: dict[str, list[str]]) -> pd.DataFrame:
    """Selecciona las variables y fija los tipos (las categóricas con categorías fijas)."""
    X = pd.DataFrame(index=df.index)
    col = lambda c: df[c] if c in df else pd.Series(np.nan, index=df.index, dtype=object)  # noqa: E731
    for c in NUMERICAS:
        X[c] = pd.to_numeric(col(c), errors="coerce").astype(float)
    for c in BOOLEANAS:
        X[c] = col(c).fillna(0).astype(int)
    for c in CATEGORICAS:
        X[c] = pd.Categorical(col(c), categories=categorias[c])
    return X[FEATURES]


@dataclass
class Estimacion:
    precio: float
    precio_m2: float
    contribuciones: list[tuple[str, float]]  # (variable legible, efecto en %), de mayor a menor
    supuestos: list[str]                      # valores rellenados por defecto


class PriceModel:
    """Envoltorio del modelo guardado: predicción y explicación de un piso hipotético o real."""

    def __init__(self, path: str | Path = MODEL_PATH, meta: str | Path = META_PATH):
        self.model = lgb.Booster(model_str=gzip.decompress(Path(path).read_bytes()).decode())
        m = json.loads(Path(meta).read_text(encoding="utf-8"))
        self.categorias: dict[str, list[str]] = m["categorias"]
        self.defaults_barrio = pd.DataFrame(m["defaults_barrio"]).T
        self.defaults_distrito = pd.DataFrame(m["defaults_distrito"]).T
        self.metricas: dict = m.get("metricas", {})
        self.version: str = m.get("version", "")

    # ---------------------------------------------------------------- predicción en lote
    def predecir(self, df: pd.DataFrame) -> np.ndarray:
        return np.exp(self.model.predict(preparar_X(df, self.categorias)))

    # ---------------------------------------------------------------- un piso
    def completar(self, piso: dict) -> tuple[dict, list[str]]:
        """Rellena lo que falta con valores típicos del barrio (o del distrito)."""
        piso = {k: v for k, v in piso.items() if v is not None}
        supuestos: list[str] = []
        ref: Optional[pd.Series] = None
        if piso.get("barrio") in self.defaults_barrio.index:
            ref = self.defaults_barrio.loc[piso["barrio"]]
            piso.setdefault("distrito", ref["distrito"])
        elif piso.get("distrito") in self.defaults_distrito.index:
            ref = self.defaults_distrito.loc[piso["distrito"]]
            supuestos.append("ubicación media del distrito")
        if ref is not None:
            for c in ("lat", "lon", "dist_centro_km", "dist_metro_km", "dist_castellana_km",
                      "calidad_catastral"):
                piso.setdefault(c, float(ref[c]))
            for c, txt in (("planta", "planta"), ("anio_construccion", "año de construcción")):
                if c not in piso:
                    piso[c] = float(ref[c])
                    supuestos.append(f"{txt} habitual en la zona ({int(ref[c])})")
        if "banos" not in piso and "superficie_m2" in piso:
            piso["banos"] = 1 if piso["superficie_m2"] < 90 else 2
            supuestos.append(f"{piso['banos']} baño" + ("s" if piso["banos"] > 1 else ""))
        if "habitaciones" not in piso and "superficie_m2" in piso:
            piso["habitaciones"] = max(1, min(5, round(piso["superficie_m2"] / 30)))
            supuestos.append(f"{piso['habitaciones']} habitaciones")
        if "ascensor" not in piso:
            supuestos.append("sin ascensor (dime si lo tiene)")
        piso.setdefault("estado", "buen estado")
        return piso, supuestos

    def estimar(self, piso: dict) -> Estimacion:
        piso, supuestos = self.completar(piso)
        X = preparar_X(pd.DataFrame([piso]), self.categorias)
        log_pred = float(self.model.predict(X)[0])
        contrib = self.model.predict(X, pred_contrib=True)[0][:-1]  # el último es el valor base
        # Agrupa lat/lon (la misma idea) y pasa de log a % de efecto
        por_var: dict[str, float] = {}
        for nombre, v in zip(FEATURES, contrib):
            et = ETIQUETAS[nombre]
            por_var[et] = por_var.get(et, 0.0) + float(v)
        efectos = sorted(((k, (np.exp(v) - 1) * 100) for k, v in por_var.items()),
                         key=lambda kv: -abs(kv[1]))
        precio = float(np.exp(log_pred))
        sup = piso.get("superficie_m2") or np.nan
        return Estimacion(precio=precio, precio_m2=precio / sup if sup else float("nan"),
                          contribuciones=efectos[:4], supuestos=supuestos)


_CACHE: dict[str, PriceModel] = {}


def cargar_modelo(path: str | Path = MODEL_PATH) -> Optional[PriceModel]:
    """Devuelve el modelo si existe; None si aún no se ha entrenado."""
    key = str(path)
    if key not in _CACHE:
        if not Path(path).exists() or not META_PATH.exists():
            return None
        _CACHE[key] = PriceModel(path)
    return _CACHE[key]
