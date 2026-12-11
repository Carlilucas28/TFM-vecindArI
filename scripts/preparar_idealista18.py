"""Descarga y limpia idealista18 (Madrid, venta, 2018) y lo deja listo para la app.

    pip install rdata shapely
    python scripts/preparar_idealista18.py

Genera:
  data/idealista18_madrid_venta.csv   un anuncio por fila, limpio, con barrio y distrito
  data/barrios_madrid.geojson          los 135 barrios de idealista (para mapas)
  data/limpieza_idealista18.json       cuántas filas elimina cada regla (para la memoria)

Fuente: paquete R idealista18 (https://github.com/paezha/idealista18), licencia ODbL 1.0.
"""
from __future__ import annotations

import json
import sys
import urllib.request
import warnings
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data"
BASE = "https://raw.githubusercontent.com/paezha/idealista18/master/data/"

# Código oficial de distrito (penúltimo bloque de LOCATIONID) -> nombre
DISTRITOS = {
    "01": "Centro", "02": "Arganzuela", "03": "Retiro", "04": "Salamanca", "05": "Chamartín",
    "06": "Tetuán", "07": "Chamberí", "08": "Fuencarral-El Pardo", "09": "Moncloa-Aravaca",
    "10": "Latina", "11": "Carabanchel", "12": "Usera", "13": "Puente de Vallecas",
    "14": "Moratalaz", "15": "Ciudad Lineal", "16": "Hortaleza", "17": "Villaverde",
    "18": "Villa de Vallecas", "19": "Vicálvaro", "20": "San Blas-Canillejas", "21": "Barajas",
}


def descargar(nombre: str) -> Path:
    RAW.mkdir(parents=True, exist_ok=True)
    destino = RAW / nombre
    if not destino.exists():
        print(f"Descargando {nombre}…")
        urllib.request.urlretrieve(BASE + nombre, destino)
    return destino


def leer_rda(path: Path):
    import rdata  # import aquí: solo hace falta para preparar los datos
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return rdata.conversion.convert(rdata.parser.parse_file(path), default_encoding="utf8")


def poligonos():
    from shapely.geometry import Polygon, MultiPolygon, mapping
    p = leer_rda(descargar("Madrid_Polygons.rda"))["Madrid_Polygons"]
    barrios = []
    for _, row in p.iterrows():
        geom = row["geometry"]
        # sfg POLYGON = lista de anillos; MULTIPOLYGON = lista de polígonos
        if len(geom) and hasattr(geom[0], "shape"):
            shape = Polygon(geom[0], geom[1:])
        else:
            shape = MultiPolygon([Polygon(pl[0], pl[1:]) for pl in geom])
        cod = row["LOCATIONID"].split("-")[-2]
        barrios.append({"barrio": row["LOCATIONNAME"], "distrito": DISTRITOS[cod],
                        "id": row["LOCATIONID"], "shape": shape})
    geojson = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {k: b[k] for k in ("barrio", "distrito", "id")},
         "geometry": mapping(b["shape"])} for b in barrios]}
    return barrios, geojson


def asignar_barrio(df: pd.DataFrame, barrios) -> pd.DataFrame:
    from shapely import STRtree, points
    pts = points(df["LONGITUDE"].to_numpy(float), df["LATITUDE"].to_numpy(float))
    tree = STRtree([b["shape"] for b in barrios])
    idx_pt, idx_poly = tree.query(pts, predicate="within")
    df = df.copy()
    df["barrio"] = None
    df["distrito"] = None
    cols = df.columns.get_indexer(["barrio", "distrito"])
    for i, j in zip(idx_pt, idx_poly):
        df.iat[i, cols[0]] = barrios[j]["barrio"]
        df.iat[i, cols[1]] = barrios[j]["distrito"]
    return df


def main() -> None:
    df = leer_rda(descargar("Madrid_Sale.rda"))["Madrid_Sale"].drop(columns="geometry")
    log = {"filas_originales": len(df)}

    # 1) Un mismo piso aparece en varios trimestres: nos quedamos con el último.
    df = df.sort_values("PERIOD").drop_duplicates("ASSETID", keep="last")
    log["tras_quitar_repetidos"] = len(df)

    # 2) Valores imposibles o extremos (umbrales documentados para la memoria).
    reglas = {
        "superficie_20_600": df["CONSTRUCTEDAREA"].between(20, 600),
        "habitaciones_0_10": df["ROOMNUMBER"].between(0, 10),
        "banos_1_8": df["BATHNUMBER"].between(1, 8),
        "precio_30k_6M": df["PRICE"].between(30_000, 6_000_000),
        "precio_m2_800_15000": df["UNITPRICE"].between(800, 15_000),
        "metro_menos_5km": df["DISTANCE_TO_METRO"] <= 5,
    }
    keep = pd.Series(True, index=df.index)
    log["eliminadas_por_regla"] = {}
    for nombre, ok in reglas.items():
        ok = ok.fillna(False).astype(bool)
        log["eliminadas_por_regla"][nombre] = int((keep & ~ok).sum())
        keep &= ok
    df = df[keep]
    log["tras_limpieza"] = len(df)

    # 3) Barrio y distrito por punto en polígono.
    barrios, geojson = poligonos()
    df = asignar_barrio(df, barrios)
    log["sin_barrio_descartadas"] = int(df["barrio"].isna().sum())
    df = df[df["barrio"].notna()]

    # 4) Precios muy alejados de su barrio: suelen ser nudas propiedades, subastas,
    #    cooperativas o errores al teclear. Se quitan los que valen menos del 40 % o más
    #    del 300 % de la mediana de €/m² de su barrio.
    rel = df["UNITPRICE"] / df.groupby("barrio")["UNITPRICE"].transform("median")
    log["precio_atipico_barrio_descartadas"] = int((~rel.between(0.4, 3.0)).sum())
    df = df[rel.between(0.4, 3.0)]
    log["filas_finales"] = len(df)

    anio = df["CADCONSTRUCTIONYEAR"].where(df["CADCONSTRUCTIONYEAR"].between(1700, 2018))
    anio = anio.fillna(df["CONSTRUCTIONYEAR"].where(df["CONSTRUCTIONYEAR"].between(1700, 2018)))
    estado = pd.Series("buen estado", index=df.index)
    estado[df["BUILTTYPEID_1"] == 1] = "obra nueva"
    estado[df["BUILTTYPEID_2"] == 1] = "a reformar"
    b = lambda c: df[c].fillna(0).astype(int)

    out = pd.DataFrame({
        "external_id": df["ASSETID"],
        "periodo": df["PERIOD"].astype(int),
        "precio": df["PRICE"].round().astype(int),
        "precio_m2": df["UNITPRICE"].round(1),
        "superficie_m2": df["CONSTRUCTEDAREA"].astype(int),
        "habitaciones": df["ROOMNUMBER"].astype(int),
        "banos": df["BATHNUMBER"].astype(int),
        "planta": df["FLOORCLEAN"].astype("Int64"),
        "exterior": (df["FLATLOCATIONID"] == 1).fillna(False).astype(int),
        "ascensor": b("HASLIFT"), "terraza": b("HASTERRACE"),
        "garaje": b("HASPARKINGSPACE"), "aire_acondicionado": b("HASAIRCONDITIONING"),
        "piscina": b("HASSWIMMINGPOOL"), "portero": b("HASDOORMAN"),
        "jardin": b("HASGARDEN"), "trastero": b("HASBOXROOM"),
        "armarios": b("HASWARDROBE"), "atico": b("ISINTOPFLOOR"),
        "duplex": b("ISDUPLEX"), "estudio": b("ISSTUDIO"),
        "anio_construccion": anio.astype("Int64"),
        "estado": estado,
        "calidad_catastral": df["CADASTRALQUALITYID"].astype("Int64"),
        "dist_centro_km": df["DISTANCE_TO_CITY_CENTER"].round(3),
        "dist_metro_km": df["DISTANCE_TO_METRO"].round(3),
        "dist_castellana_km": df["DISTANCE_TO_CASTELLANA"].round(3),
        "lat": df["LATITUDE"].round(6), "lon": df["LONGITUDE"].round(6),
        "barrio": df["barrio"], "distrito": df["distrito"],
    })
    OUT.mkdir(exist_ok=True)
    out.to_csv(OUT / "idealista18_madrid_venta.csv", index=False)
    (OUT / "barrios_madrid.geojson").write_text(json.dumps(geojson), encoding="utf-8")
    (OUT / "limpieza_idealista18.json").write_text(json.dumps(log, indent=2), encoding="utf-8")
    print(json.dumps(log, indent=2))


if __name__ == "__main__":
    sys.exit(main())
