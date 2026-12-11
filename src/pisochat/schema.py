"""Modelos de datos: anuncio, filtros de búsqueda y actualizaciones de filtros.

La separación importante del proyecto es esta:
  - El LLM (o las reglas) SOLO produce un `FilterUpdate` (datos estructurados).
  - Un repositorio SQL ejecuta la búsqueda con esos filtros, de forma determinista.
El modelo nunca escribe SQL ni inventa anuncios.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

Estado = Literal["obra nueva", "buen estado", "a reformar"]
Orden = Literal["mejor_precio", "precio_asc", "precio_desc", "superficie_desc", "precio_m2_asc",
                "metro_cerca", "recientes"]

# Características sí/no que se pueden filtrar (mismo nombre en Listing, filtros y SQL).
BOOL_FILTROS = ("exterior", "ascensor", "terraza", "garaje", "aire_acondicionado", "piscina",
                "portero", "jardin", "trastero", "atico")

# Grupos de filtros que se pueden quitar por su nombre («quita el límite de precio»).
GrupoFiltro = Literal[
    "ubicacion", "precio", "precio_relativo", "habitaciones", "banos", "superficie", "planta",
    "antiguedad", "estado", "metro", "centro", "exterior", "ascensor", "terraza", "garaje",
    "aire_acondicionado", "piscina", "portero", "jardin", "trastero", "atico", "orden",
]


class Listing(BaseModel):
    """Un anuncio normalizado. Toda fuente de datos se convierte a esto."""

    source: str
    external_id: str
    titulo: str
    distrito: str
    barrio: str
    lat: float
    lon: float
    precio: int                      # euros (venta)
    precio_m2: float
    precio_rel_barrio: float         # precio_m2 / mediana del barrio (1.0 = en la mediana)
    precio_estimado: Optional[float] = None    # predicción del modelo (fuera de muestra)
    precio_rel_modelo: Optional[float] = None  # precio / precio_estimado (0.85 = 15 % por debajo)
    superficie_m2: int
    habitaciones: int
    banos: int
    planta: Optional[int] = None     # 0 = bajo
    exterior: bool = False
    ascensor: bool = False
    terraza: bool = False
    garaje: bool = False
    aire_acondicionado: bool = False
    piscina: bool = False
    portero: bool = False
    jardin: bool = False
    trastero: bool = False
    atico: bool = False
    duplex: bool = False
    estudio: bool = False
    anio_construccion: Optional[int] = None
    estado: Estado = "buen estado"
    dist_centro_km: float
    dist_metro_km: float
    periodo: int                     # trimestre del anuncio, AAAAMM (201803…201812)


class SearchFilters(BaseModel):
    """Estado actual de la búsqueda."""

    # Ubicación: un anuncio cumple si está en CUALQUIERA de los distritos o barrios (OR).
    distritos: list[str] = Field(default_factory=list)
    barrios: list[str] = Field(default_factory=list)
    precio_min: Optional[int] = None
    precio_max: Optional[int] = None
    precio_rel_max: Optional[float] = None
    habitaciones_min: Optional[int] = None
    habitaciones_max: Optional[int] = None
    banos_min: Optional[int] = None
    superficie_min: Optional[int] = None
    superficie_max: Optional[int] = None
    planta_min: Optional[int] = None
    planta_max: Optional[int] = None
    anio_min: Optional[int] = None
    anio_max: Optional[int] = None
    estados: list[Estado] = Field(default_factory=list)
    dist_metro_max_km: Optional[float] = None
    dist_centro_max_km: Optional[float] = None
    exterior: Optional[bool] = None
    ascensor: Optional[bool] = None
    terraza: Optional[bool] = None
    garaje: Optional[bool] = None
    aire_acondicionado: Optional[bool] = None
    piscina: Optional[bool] = None
    portero: Optional[bool] = None
    jardin: Optional[bool] = None
    trastero: Optional[bool] = None
    atico: Optional[bool] = None
    incluir_anomalos: bool = False  # pisos a menos del 60 % de su precio estimado
    orden: Orden = "mejor_precio"   # por defecto: más por debajo de su precio estimado primero


class FilterUpdate(BaseModel):
    """Cambio incremental sobre los filtros. `None`/vacío significa «no tocar».

    Es también el esquema de la herramienta que se le da al LLM (tool calling).
    """

    distritos: list[str] = Field(default_factory=list, description="Distritos de Madrid capital.")
    barrios: list[str] = Field(default_factory=list, description="Barrios de Madrid capital.")
    zonas: list[str] = Field(
        default_factory=list,
        description="Zonas informales: norte, sur, este, oeste, almendra central.")
    ubicacion_modo: Literal["reemplazar", "anadir"] = Field(
        "reemplazar",
        description="'reemplazar' si el usuario cambia de zona; 'anadir' si dice 'también', 'además'.")
    precio_min: Optional[int] = Field(None, description="Euros (precio total de venta).")
    precio_max: Optional[int] = Field(None, description="Euros (precio total de venta).")
    precio_rel_max: Optional[float] = Field(
        None, description="Máximo de (precio del piso ÷ precio que estima el modelo para él).")
    habitaciones_min: Optional[int] = None
    habitaciones_max: Optional[int] = None
    banos_min: Optional[int] = None
    superficie_min: Optional[int] = Field(None, description="Metros cuadrados.")
    superficie_max: Optional[int] = Field(None, description="Metros cuadrados.")
    planta_min: Optional[int] = Field(None, description="0 = bajo.")
    planta_max: Optional[int] = Field(None, description="0 = bajo.")
    anio_min: Optional[int] = Field(None, description="Año de construcción mínimo.")
    anio_max: Optional[int] = Field(None, description="Año de construcción máximo.")
    estados: list[Estado] = Field(default_factory=list)
    dist_metro_max_km: Optional[float] = Field(None, description="Distancia máxima al metro, km.")
    dist_centro_max_km: Optional[float] = Field(None, description="Distancia máxima a Sol, km.")
    exterior: Optional[bool] = None
    ascensor: Optional[bool] = None
    terraza: Optional[bool] = None
    garaje: Optional[bool] = None
    aire_acondicionado: Optional[bool] = None
    piscina: Optional[bool] = None
    portero: Optional[bool] = None
    jardin: Optional[bool] = None
    trastero: Optional[bool] = None
    atico: Optional[bool] = None
    incluir_anomalos: Optional[bool] = Field(
        None, description="True si pide ver también los pisos con precio anómalo (nudas propiedades, errores).")
    orden: Optional[Orden] = Field(
        None, description="mejor_precio: más por debajo de su precio estimado primero; "
        "precio_asc: más baratos primero; precio_desc: más caros primero; superficie_desc: más "
        "grandes primero; precio_m2_asc: menor €/m² primero; metro_cerca: más cerca del metro primero; "
        "recientes: anuncios más recientes primero.")
    limpiar: list[GrupoFiltro] = Field(
        default_factory=list,
        description="Grupos de filtros que el usuario pide quitar ('quita el límite de precio').")
    reset: bool = Field(False, description="True si el usuario quiere empezar una búsqueda nueva.")
    pide_alquiler: bool = Field(False, description="True si el usuario busca alquiler.")
    no_soportado: list[str] = Field(
        default_factory=list,
        description="Criterios pedidos que no se pueden filtrar con los datos disponibles.")
    pregunta_aclaratoria: Optional[str] = Field(
        None,
        description="Solo si el mensaje trata de pisos pero no contiene ningún criterio utilizable: "
        "una pregunta corta en español para pedir lo que falta.")
    fuera_de_tema: bool = Field(
        False, description="True si el mensaje no tiene nada que ver con pisos o vivienda.")

    def is_empty(self) -> bool:
        """True si no cambia ningún filtro (los avisos no cuentan)."""
        data = self.model_dump(exclude={"ubicacion_modo", "pregunta_aclaratoria",
                                        "no_soportado", "pide_alquiler", "fuera_de_tema"})
        return not any(v not in (None, [], False) for v in data.values())


_LOCATION = ("distritos", "barrios")
_LISTS = ("estados",)
_SCALARS = (
    "precio_min", "precio_max", "precio_rel_max", "habitaciones_min", "habitaciones_max",
    "banos_min", "superficie_min", "superficie_max", "planta_min", "planta_max", "anio_min",
    "anio_max", "dist_metro_max_km", "dist_centro_max_km", *BOOL_FILTROS, "incluir_anomalos",
    "orden",
)
GRUPOS: dict[str, tuple[str, ...]] = {
    "ubicacion": _LOCATION,
    "precio": ("precio_min", "precio_max"),
    "precio_relativo": ("precio_rel_max",),
    "habitaciones": ("habitaciones_min", "habitaciones_max"),
    "banos": ("banos_min",),
    "superficie": ("superficie_min", "superficie_max"),
    "planta": ("planta_min", "planta_max"),
    "antiguedad": ("anio_min", "anio_max"),
    "estado": ("estados",),
    "metro": ("dist_metro_max_km",),
    "centro": ("dist_centro_max_km",),
    **{b: (b,) for b in BOOL_FILTROS},
    "orden": ("orden",),
}
_RANGOS = (("precio_min", "precio_max"), ("habitaciones_min", "habitaciones_max"),
           ("superficie_min", "superficie_max"), ("planta_min", "planta_max"),
           ("anio_min", "anio_max"))


def _dedupe(items: list) -> list:
    return list(dict.fromkeys(items))


def apply_update(current: SearchFilters, upd: FilterUpdate) -> SearchFilters:
    """Aplica un `FilterUpdate` sobre los filtros actuales y devuelve los nuevos.

    Las zonas de `upd` deben venir ya convertidas en distritos (lo hace el extractor).
    """
    if upd.reset:
        current = SearchFilters()
    data = current.model_dump()
    defaults = SearchFilters().model_dump()

    for grupo in upd.limpiar:
        for campo in GRUPOS[grupo]:
            data[campo] = defaults[campo]

    if any(getattr(upd, f) for f in _LOCATION) and upd.ubicacion_modo == "reemplazar":
        for f in _LOCATION:
            data[f] = []
    for f in _LOCATION:
        data[f] = _dedupe(data[f] + list(getattr(upd, f)))

    for f in _LISTS:
        if getattr(upd, f):
            data[f] = _dedupe(list(getattr(upd, f)))

    for f in _SCALARS:
        v = getattr(upd, f)
        if v is not None:
            data[f] = v

    # Coherencia: negativos fuera; rangos invertidos se intercambian.
    for lo, hi in _RANGOS:
        for k in (lo, hi):
            if data[k] is not None and data[k] < 0:
                data[k] = None
        if data[lo] is not None and data[hi] is not None and data[lo] > data[hi]:
            data[lo], data[hi] = data[hi], data[lo]
    for k in ("precio_rel_max", "dist_metro_max_km", "dist_centro_max_km"):
        if data[k] is not None and data[k] <= 0:
            data[k] = None
    return SearchFilters(**data)


# --------------------------------------------------------------------------------------
# Otras herramientas del asistente (además de actualizar la búsqueda)
# --------------------------------------------------------------------------------------
class ConsultaPrecio(BaseModel):
    """Pregunta de precio: un piso de la lista actual o uno hipotético."""

    numero_resultado: Optional[int] = Field(
        None, description="Si pregunta por un piso de la lista mostrada («el piso 3», «el segundo»): su número (1 = el primero).")
    barrio: Optional[str] = None
    distrito: Optional[str] = None
    superficie_m2: Optional[int] = None
    habitaciones: Optional[int] = None
    banos: Optional[int] = None
    planta: Optional[int] = Field(None, description="0 = bajo.")
    anio_construccion: Optional[int] = None
    estado: Optional[Estado] = None
    exterior: Optional[bool] = None
    ascensor: Optional[bool] = None
    terraza: Optional[bool] = None
    garaje: Optional[bool] = None
    aire_acondicionado: Optional[bool] = None
    piscina: Optional[bool] = None
    portero: Optional[bool] = None
    jardin: Optional[bool] = None
    trastero: Optional[bool] = None
    atico: Optional[bool] = None
    precio_pedido: Optional[int] = Field(
        None, description="Si menciona lo que piden por él («piden 300.000»), en euros.")


class ConsultaZona(BaseModel):
    """Pregunta sobre el mercado de una zona («¿cuánto cuesta el m² en Tetuán?»)."""

    distritos: list[str] = Field(default_factory=list)
    barrios: list[str] = Field(default_factory=list)
    zonas: list[str] = Field(default_factory=list,
                             description="norte, sur, este, oeste, almendra central.")
