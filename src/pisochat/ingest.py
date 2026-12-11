"""Carga los anuncios en la base de datos.

    python -m pisochat.ingest                      # idealista18 desde data/idealista18_madrid_venta.csv
    python -m pisochat.ingest --csv otra_ruta.csv  # mismo formato, otra ruta

(Ejecutar desde la carpeta del proyecto con PYTHONPATH=src.)
"""
from __future__ import annotations

import argparse

from .repository import SQLiteRepository
from .sources import IdealistaSource, ListingSource
from .sources.idealista import DEFAULT_CSV


def ingest(repo: SQLiteRepository, source: ListingSource) -> int:
    return repo.replace_source(source.name, source.fetch())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--db", default="data/pisos.db")
    ap.add_argument("--csv", default=str(DEFAULT_CSV))
    a = ap.parse_args()
    src = IdealistaSource(a.csv)
    print(f"{ingest(SQLiteRepository(a.db), src)} anuncios cargados desde '{src.name}' en {a.db}")


if __name__ == "__main__":
    main()
