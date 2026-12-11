"""Contrato de una fuente de datos.

Para cambiar de datos (por ejemplo, de idealista18 a los anuncios actuales del propio
portal) solo hay que escribir otra clase que herede de `ListingSource` y devuelva `Listing`. El resto de la aplicación (SQL,
extractor de filtros, chat, interfaz) no cambia.

Ejemplos de fuentes posibles: la base de datos interna del portal, un CSV exportado, la API oficial de un portal
(si se obtiene acceso), el feed XML de una inmobiliaria, un acuerdo con un agregador.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Iterator

from ..schema import Listing


class ListingSource(ABC):
    #: Identificador estable de la fuente; se guarda en cada anuncio.
    name: str

    @abstractmethod
    def fetch(self) -> Iterator[Listing]:
        """Devuelve los anuncios actuales de la fuente, ya normalizados."""
