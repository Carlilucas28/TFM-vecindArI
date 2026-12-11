"""Entrena y compara modelos de precio y guarda el mejor.

    python scripts/entrenar_modelo_precio.py            # completo (~5-10 min)
    python scripts/entrenar_modelo_precio.py --rapido   # menos iteraciones de búsqueda

Qué hace:
  1. Compara con validación cruzada (5 particiones) cuatro modelos que predicen log(precio):
       - baseline: mediana de €/m² del barrio × superficie (sin aprendizaje)
       - regresión lineal (Ridge) con barrio y estado en one-hot
       - Random Forest
       - LightGBM (gradient boosting) con valores por defecto
  2. Ajusta los hiperparámetros de LightGBM con búsqueda aleatoria.
  3. Registra cada modelo en MLflow (parámetros, métricas y el modelo final, que además se
     registra en el Model Registry como «modelo_precio_madrid»).
  4. Guarda:
       models/modelo_precio.txt.gz      modelo final (formato nativo de LightGBM, portable)
       models/modelo_precio_meta.json   categorías, valores típicos por zona y métricas
       models/metricas.json             tabla comparativa (para la memoria)
       data/precio_estimado_oof.csv     predicción fuera de muestra para cada piso
                                        (la usa la app para «chollo» y «precio estimado»)

Ver resultados en MLflow:  mlflow ui --backend-store-uri sqlite:///mlflow.db
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import warnings
from datetime import date
from pathlib import Path

os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")
warnings.filterwarnings("ignore")

import gzip

import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold, RandomizedSearchCV
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from pisochat.modelo import BOOLEANAS, CATEGORICAS, FEATURES, NUMERICAS, preparar_X  # noqa: E402

SEED = 42


def metricas(y_true_log: np.ndarray, y_pred_log: np.ndarray) -> dict:
    """Métricas en euros (lo que entiende el usuario) y R² en escala log."""
    yt, yp = np.exp(y_true_log), np.exp(y_pred_log)
    err = np.abs(yp - yt)
    ss_res = ((y_true_log - y_pred_log) ** 2).sum()
    ss_tot = ((y_true_log - y_true_log.mean()) ** 2).sum()
    return {
        "mae_eur": float(err.mean()),
        "mediana_error_abs_eur": float(np.median(err)),
        "mape_pct": float((err / yt).mean() * 100),
        "mdape_pct": float(np.median(err / yt) * 100),
        "pct_error_menor_10": float((err / yt < 0.10).mean() * 100),
        "r2_log": float(1 - ss_res / ss_tot),
    }


def oof(modelo_factory, X: pd.DataFrame, y: np.ndarray, kf: KFold) -> np.ndarray:
    """Predicciones fuera de muestra: cada piso se predice con un modelo que no lo vio."""
    pred = np.zeros(len(y))
    for tr, te in kf.split(X):
        m = modelo_factory()
        m.fit(X.iloc[tr], y[tr])
        pred[te] = m.predict(X.iloc[te])
    return pred


class BaselineBarrio:
    """Mediana de €/m² del barrio (calculada solo con el conjunto de entrenamiento) × m²."""

    def fit(self, X, y):
        eur_m2 = np.exp(y) / X["superficie_m2"].to_numpy()
        s = pd.Series(eur_m2, index=X.index)
        self.por_barrio = s.groupby(X["barrio"].astype(str)).median()
        self.global_ = float(np.median(eur_m2))
        return self

    def predict(self, X):
        m2 = X["barrio"].astype(str).map(self.por_barrio).fillna(self.global_).to_numpy()
        return np.log(m2 * X["superficie_m2"].to_numpy())


def guardar_modelo(booster, carpeta: Path, categorias, defaults_barrio, defaults_distrito,
                   version: str, metricas_cv: dict, hiperparametros: dict) -> None:
    """Guarda el modelo en texto (gzip) y los metadatos en JSON: sin pickles, portable."""
    (carpeta / "modelo_precio.txt.gz").write_bytes(
        gzip.compress(booster.model_to_string().encode(), compresslevel=9))
    meta = {"version": version, "categorias": categorias, "metricas": metricas_cv,
            "hiperparametros": hiperparametros,
            "defaults_barrio": json.loads(defaults_barrio.to_json(orient="index", force_ascii=False)),
            "defaults_distrito": json.loads(defaults_distrito.to_json(orient="index", force_ascii=False))}
    (carpeta / "modelo_precio_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rapido", action="store_true", help="búsqueda de hiperparámetros más corta")
    a = ap.parse_args()

    df = pd.read_csv(ROOT / "data" / "idealista18_madrid_venta.csv")
    categorias = {c: sorted(df[c].dropna().unique().tolist()) for c in CATEGORICAS}
    X = preparar_X(df, categorias)
    y = np.log(df["precio"].to_numpy(float))
    kf = KFold(n_splits=5, shuffle=True, random_state=SEED)
    print(f"{len(df):,} pisos · {len(FEATURES)} variables")

    mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
    mlflow.set_experiment("modelo_precio")
    resultados: dict[str, dict] = {}

    def evaluar(nombre: str, factory, params: dict) -> np.ndarray:
        t0 = time.time()
        pred = oof(factory, X, y, kf)
        met = metricas(y, pred) | {"segundos_cv": round(time.time() - t0, 1)}
        resultados[nombre] = met
        with mlflow.start_run(run_name=nombre):
            mlflow.log_params(params | {"cv": "KFold(5, shuffle)", "target": "log(precio)"})
            mlflow.log_metrics(met)
        print(f"  {nombre:<22} MAPE {met['mape_pct']:5.1f} %  MdAPE {met['mdape_pct']:5.1f} %  "
              f"MAE {met['mae_eur']:>9,.0f} €  R²(log) {met['r2_log']:.3f}  ({met['segundos_cv']} s)")
        return pred

    print("Validación cruzada (5 particiones):")
    evaluar("baseline_mediana_barrio", BaselineBarrio, {"modelo": "mediana €/m² barrio × m²"})

    num_bool = NUMERICAS + BOOLEANAS
    ridge = lambda: make_pipeline(  # noqa: E731
        ColumnTransformer([
            ("num", make_pipeline(SimpleImputer(strategy="median"), StandardScaler()), num_bool),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAS),
        ]),
        Ridge(alpha=1.0))
    # La lineal usa log(m²): el precio crece con la superficie de forma multiplicativa
    Xl = X.copy()
    Xl["superficie_m2"] = np.log(Xl["superficie_m2"])
    t0 = time.time()
    pred = oof(ridge, Xl, y, kf)
    resultados["regresion_lineal_ridge"] = metricas(y, pred) | {"segundos_cv": round(time.time() - t0, 1)}
    with mlflow.start_run(run_name="regresion_lineal_ridge"):
        mlflow.log_params({"modelo": "Ridge", "alpha": 1.0, "one_hot": ",".join(CATEGORICAS)})
        mlflow.log_metrics(resultados["regresion_lineal_ridge"])
    m = resultados["regresion_lineal_ridge"]
    print(f"  {'regresion_lineal_ridge':<22} MAPE {m['mape_pct']:5.1f} %  MdAPE {m['mdape_pct']:5.1f} %  "
          f"MAE {m['mae_eur']:>9,.0f} €  R²(log) {m['r2_log']:.3f}  ({m['segundos_cv']} s)")

    rf_params = {"n_estimators": 150, "min_samples_leaf": 2, "max_features": 0.5}
    rf = lambda: make_pipeline(  # noqa: E731
        ColumnTransformer([
            ("num", SimpleImputer(strategy="median"), num_bool),
            ("cat", OrdinalEncoder(handle_unknown="use_encoded_value", unknown_value=-1), CATEGORICAS),
        ]),
        RandomForestRegressor(**rf_params, n_jobs=-1, random_state=SEED))
    evaluar("random_forest", rf, {"modelo": "RandomForest", **rf_params})

    evaluar("lightgbm_defecto", lambda: lgb.LGBMRegressor(random_state=SEED, verbose=-1),
            {"modelo": "LightGBM", "hiperparametros": "por defecto"})

    # ---- Ajuste de hiperparámetros de LightGBM
    print("Búsqueda aleatoria de hiperparámetros de LightGBM…")
    espacio = {
        "n_estimators": [400, 800, 1200, 1600],
        "learning_rate": [0.02, 0.03, 0.05, 0.08],
        "num_leaves": [31, 63, 127, 255],
        "min_child_samples": [10, 20, 40, 80],
        "subsample": [0.7, 0.85, 1.0],
        "subsample_freq": [1],
        "colsample_bytree": [0.6, 0.8, 1.0],
        "reg_lambda": [0.0, 1.0, 5.0],
    }
    busqueda = RandomizedSearchCV(
        lgb.LGBMRegressor(random_state=SEED, verbose=-1), espacio,
        n_iter=6 if a.rapido else 20, cv=KFold(3, shuffle=True, random_state=SEED),
        scoring="neg_mean_absolute_error", random_state=SEED, n_jobs=1)
    t0 = time.time()
    busqueda.fit(X, y)
    mejores = busqueda.best_params_
    print(f"  mejores parámetros ({time.time() - t0:.0f} s): {mejores}")
    pred_oof = evaluar("lightgbm_ajustado",
                       lambda: lgb.LGBMRegressor(**mejores, random_state=SEED, verbose=-1),
                       {"modelo": "LightGBM", **mejores})

    # ---- Modelo final con todos los datos
    final = lgb.LGBMRegressor(**mejores, random_state=SEED, verbose=-1).fit(X, y)

    defaults_cols = ["lat", "lon", "dist_centro_km", "dist_metro_km", "dist_castellana_km",
                     "calidad_catastral", "planta", "anio_construccion"]
    defaults_barrio = df.groupby("barrio")[defaults_cols].median()
    defaults_barrio["distrito"] = df.groupby("barrio")["distrito"].first()
    defaults_distrito = df.groupby("distrito")[defaults_cols].median()

    out_models = ROOT / "models"
    out_models.mkdir(exist_ok=True)
    version = f"lgbm-{date.today().isoformat()}"
    guardar_modelo(final.booster_, out_models, categorias, defaults_barrio, defaults_distrito,
                   version, resultados["lightgbm_ajustado"], mejores)
    (out_models / "metricas.json").write_text(json.dumps(
        {"version": version, "n_pisos": len(df), "resultados_cv": resultados,
         "mejores_hiperparametros": mejores}, indent=2, ensure_ascii=False), encoding="utf-8")
    pd.DataFrame({"external_id": df["external_id"],
                  "precio_estimado": np.exp(pred_oof).round(-2)}).to_csv(
        ROOT / "data" / "precio_estimado_oof.csv", index=False)

    with mlflow.start_run(run_name="modelo_final"):
        mlflow.log_params({"modelo": "LightGBM", **mejores, "entrenado_con": "todos los datos"})
        mlflow.log_metrics({f"cv_{k}": v for k, v in resultados["lightgbm_ajustado"].items()})
        mlflow.log_artifact(str(out_models / "metricas.json"))
        firma = mlflow.models.infer_signature(X.head(100), final.predict(X.head(100)))
        mlflow.lightgbm.log_model(final, name="modelo", signature=firma,
                                  registered_model_name="modelo_precio_madrid")
    print(f"Guardado models/modelo_precio.txt.gz ({version}) y registrado en MLflow.")


if __name__ == "__main__":
    main()
