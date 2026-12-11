"""Lógica de conversación: estado de la búsqueda, ejecución y texto de respuesta."""
from __future__ import annotations

from dataclasses import dataclass, field

from typing import Optional

from .extractor import FilterExtractor
from .modelo import PriceModel
from .repository import ListingRepository
from .schema import (BOOL_FILTROS, GRUPOS, ConsultaPrecio, ConsultaZona, FilterUpdate, Listing,
                     SearchFilters, apply_update)

_ETIQUETA_GRUPO = {
    "ubicacion": "la zona", "precio": "el límite de precio",
    "precio_relativo": "lo de «chollo» / «buen precio»", "habitaciones": "las habitaciones",
    "banos": "los baños", "superficie": "la superficie", "planta": "la planta",
    "antiguedad": "el año de construcción", "estado": "el estado", "metro": "la distancia al metro",
    "centro": "la distancia al centro", "exterior": "lo de exterior", "ascensor": "el ascensor",
    "terraza": "la terraza", "garaje": "el garaje", "aire_acondicionado": "el aire acondicionado",
    "piscina": "la piscina", "portero": "el portero", "jardin": "el jardín",
    "trastero": "el trastero", "atico": "lo de ático",
}
_TEXTO_BOOL = {
    "exterior": ("exterior", "interior"), "ascensor": ("con ascensor", "sin ascensor"),
    "terraza": ("con terraza", "sin terraza"), "garaje": ("con garaje", "sin garaje"),
    "aire_acondicionado": ("con aire acondicionado", "sin aire acondicionado"),
    "piscina": ("con piscina", "sin piscina"), "portero": ("con portero", "sin portero"),
    "jardin": ("con jardín", "sin jardín"), "trastero": ("con trastero", "sin trastero"),
    "atico": ("ático", "que no sea ático"),
}


def num(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def eur(n: float) -> str:
    return num(n) + " €"


def pct(x: float) -> str:
    return f"{x:+.0f} %".replace("-", "−")


def _dist(km: float) -> str:
    return f"{km * 1000:.0f} m" if km < 1 else f"{km:.1f} km".replace(".", ",")


def describe(f: SearchFilters) -> str:
    """Resumen en español de los filtros activos."""
    partes: list[str] = []
    lugares = [*f.distritos, *f.barrios]
    partes.append("en " + " / ".join(lugares) if lugares else "en todo Madrid")
    if f.precio_min is not None and f.precio_max is not None:
        partes.append(f"entre {eur(f.precio_min)} y {eur(f.precio_max)}")
    elif f.precio_max is not None:
        partes.append(f"hasta {eur(f.precio_max)}")
    elif f.precio_min is not None:
        partes.append(f"desde {eur(f.precio_min)}")
    if f.precio_rel_max is not None:
        pct = round((1 - f.precio_rel_max) * 100)
        partes.append("por debajo de su precio estimado" if pct <= 0
                      else f"al menos un {pct} % por debajo de su precio estimado")
    if f.habitaciones_min is not None and f.habitaciones_min == f.habitaciones_max:
        partes.append(f"{f.habitaciones_min} hab")
    else:
        if f.habitaciones_min is not None:
            partes.append(f"≥{f.habitaciones_min} hab")
        if f.habitaciones_max is not None:
            partes.append(f"≤{f.habitaciones_max} hab")
    if f.banos_min is not None:
        partes.append(f"≥{f.banos_min} baños")
    if f.superficie_min is not None:
        partes.append(f"≥{f.superficie_min} m²")
    if f.superficie_max is not None:
        partes.append(f"≤{f.superficie_max} m²")
    if f.planta_min is not None:
        partes.append("que no sea bajo" if f.planta_min == 1 else f"planta ≥{f.planta_min}")
    if f.planta_max is not None:
        partes.append("bajo" if f.planta_max == 0 else f"planta ≤{f.planta_max}")
    if f.anio_min is not None:
        partes.append(f"construido desde {f.anio_min}")
    if f.anio_max is not None:
        partes.append(f"construido hasta {f.anio_max}")
    if f.estados:
        partes.append(" o ".join(f.estados))
    if f.dist_metro_max_km is not None:
        partes.append(f"metro a ≤{_dist(f.dist_metro_max_km)}")
    if f.dist_centro_max_km is not None:
        partes.append(f"centro a ≤{_dist(f.dist_centro_max_km)}")
    for campo in BOOL_FILTROS:
        v = getattr(f, campo)
        if v is not None:
            partes.append(_TEXTO_BOOL[campo][0 if v else 1])
    if f.incluir_anomalos:
        partes.append("incluidos precios anómalos")
    if f.orden != "mejor_precio":
        partes.append(_TEXTO_ORDEN[f.orden])
    return ", ".join(partes)


_TEXTO_ORDEN = {
    "precio_asc": "de más barato a más caro", "precio_desc": "de más caro a más barato",
    "superficie_desc": "de más grande a más pequeño", "precio_m2_asc": "de menor a mayor €/m²",
    "metro_cerca": "de más cerca a más lejos del metro", "recientes": "los más recientes primero",
}


def sugerencias(repo: ListingRepository, f: SearchFilters, top: int = 3) -> list[tuple[int, str]]:
    """Si no hay resultados: qué filtro, al quitarlo, devolvería más pisos."""
    defaults = SearchFilters().model_dump()
    out = []
    for grupo, campos in GRUPOS.items():
        if grupo == "orden":
            continue
        g = f.model_copy(update={c: defaults[c] for c in campos})
        if g == f:
            continue
        n = repo.count(g)
        if n:
            out.append((n, _ETIQUETA_GRUPO[grupo]))
    return sorted(out, reverse=True)[:top]


@dataclass
class Turn:
    texto: str
    filtros: SearchFilters
    total: int = 0
    items: list[Listing] = field(default_factory=list)
    buscado: bool = False  # False si solo hubo una pregunta o un aviso


class ChatSession:
    def __init__(self, repo: ListingRepository, extractor: FilterExtractor, page_size: int = 10,
                 modelo: Optional[PriceModel] = None):
        self.repo = repo
        self.extractor = extractor
        self.page_size = page_size
        self.modelo = modelo
        self.filters = SearchFilters()
        self.offset = 0
        self.total = 0
        self.mostrados: list[Listing] = []  # pisos de la lista actual, numerados desde 1

    # -- entrada por chat ---------------------------------------------------------------
    def send(self, message: str) -> Turn:
        if hasattr(self.extractor, "set_mostrados"):
            self.extractor.set_mostrados(len(self.mostrados))
        elif hasattr(self.extractor, "mostrados"):
            self.extractor.mostrados = len(self.mostrados)
        res = self.extractor.extract(message, self.filters)
        avisos = " ".join(res.avisos)
        if res.accion == "estimar_precio" and res.consulta_precio is not None:
            texto = self.responder_precio(res.consulta_precio)
            return Turn(texto=" ".join(x for x in (texto, avisos) if x), filtros=self.filters)
        if res.accion == "estadisticas_zona" and res.consulta_zona is not None:
            texto = self.responder_zona(res.consulta_zona)
            return Turn(texto=" ".join(x for x in (texto, avisos) if x), filtros=self.filters)
        if res.update.is_empty():  # nada que cambiar: se pregunta/avisa sin relanzar la búsqueda
            return Turn(texto=" ".join(x for x in (res.pregunta, avisos) if x), filtros=self.filters)
        return self._apply(res.update, avisos)

    # -- herramienta: estimar precio ----------------------------------------------------
    def responder_precio(self, c: ConsultaPrecio) -> str:
        if self.modelo is None:
            return ("Todavía no hay modelo de precio entrenado. Ejecuta "
                    "`python scripts/entrenar_modelo_precio.py` y vuelve a arrancar la app.")
        margen = self.modelo.metricas.get("mdape_pct", 10)
        if c.numero_resultado is not None:
            n = c.numero_resultado
            if not 1 <= n <= len(self.mostrados):
                return (f"No tengo un piso número {n} en la lista; ahora hay {len(self.mostrados)}."
                        if self.mostrados else "Primero busca pisos y luego pregúntame por uno de la lista.")
            l = self.mostrados[n - 1]
            piso = l.model_dump(exclude={"source", "external_id", "titulo", "precio", "precio_m2",
                                         "precio_rel_barrio", "precio_estimado",
                                         "precio_rel_modelo", "periodo"})
            est = self.modelo.estimar(piso)
            # Para un piso del dataset se usa la predicción fuera de muestra (el modelo final
            # ya lo vio al entrenar y su predicción sería optimista).
            estimado = l.precio_estimado or est.precio
            nombre, pedido, supuestos = f"el piso {n} ({l.titulo}, {l.superficie_m2} m²)", l.precio, []
        else:
            if not (c.barrio or c.distrito) or not c.superficie_m2:
                return ("Para estimar el precio necesito al menos la zona (barrio o distrito) y los "
                        "metros cuadrados. Por ejemplo: «¿cuánto debería costar un piso de 80 m² en "
                        "Tetuán con ascensor?». También puedo valorar un piso de la lista: «¿está caro el 3?».")
            piso = c.model_dump(exclude={"numero_resultado", "precio_pedido"}, exclude_none=True)
            est = self.modelo.estimar(piso)
            estimado, pedido, supuestos = est.precio, c.precio_pedido, est.supuestos
            nombre = f"un piso de {c.superficie_m2} m² en {c.barrio or c.distrito}"
        sup = piso.get("superficie_m2")
        texto = (f"El modelo estima **{eur(estimado)}** para {nombre}"
                 + (f" ({num(estimado / sup)} €/m²)" if sup else "")
                 + f", con un margen de error típico de ±{margen:.0f} %.")
        if pedido:
            d = (pedido / estimado - 1) * 100
            if abs(d) <= margen:
                veredicto = "está en línea con lo estimado"
            elif d < 0:
                veredicto = f"está un {abs(d):.0f} % **por debajo** de lo estimado: buen precio"
            else:
                veredicto = f"está un {d:.0f} % **por encima** de lo estimado: caro"
            texto += f" Se piden {eur(pedido)}, así que {veredicto}."
            if d <= -40:
                texto += (" Ojo: una diferencia tan grande suele indicar una nuda propiedad, una "
                          "subasta o un error en el anuncio.")
        if est.contribuciones:
            texto += (" Lo que más pesa en la estimación, frente a un piso medio de Madrid: "
                      + ", ".join(f"{k} ({pct(v)})" for k, v in est.contribuciones) + ".")
        if supuestos:
            texto += " He supuesto: " + "; ".join(supuestos) + "."
        return texto

    # -- herramienta: estadísticas de zona ----------------------------------------------
    def responder_zona(self, c: ConsultaZona) -> str:
        f = SearchFilters(distritos=c.distritos, barrios=c.barrios)
        r = self.repo.resumen_zona(f)
        if r is None:
            return "No tengo pisos en esa zona."
        madrid = self.repo.resumen_zona(SearchFilters())
        nombre = " / ".join([*c.distritos, *c.barrios]) or "todo Madrid"
        texto = (f"En {nombre} hay {num(r.anuncios)} pisos en venta (anuncios de 2018). Precio mediano: "
                 f"**{eur(r.mediana_precio)}** y **{num(r.mediana_eur_m2)} €/m²**; el 80 % central "
                 f"va de {num(r.p10_eur_m2)} a {num(r.p90_eur_m2)} €/m².")
        if madrid and (c.distritos or c.barrios):
            d = (r.mediana_eur_m2 / madrid.mediana_eur_m2 - 1) * 100
            texto += (f" Es un {abs(d):.0f} % {'más caro' if d > 0 else 'más barato'} por m² que la "
                      f"mediana de Madrid ({num(madrid.mediana_eur_m2)} €/m²).")
        texto += (f" Superficie mediana: {num(r.mediana_superficie)} m²; {r.pct_ascensor:.0f} % con "
                  f"ascensor y {r.pct_terraza:.0f} % con terraza.")
        if len(r.barrios) > 2:
            caros = ", ".join(f"{b['barrio']} ({num(b['eur_m2_medio'])} €/m²)" for b in r.barrios[:2])
            baratos = ", ".join(f"{b['barrio']} ({num(b['eur_m2_medio'])} €/m²)" for b in r.barrios[-2:][::-1])
            texto += f" Barrios más caros: {caros}. Más baratos: {baratos}."
        return texto

    # -- entrada por formulario ---------------------------------------------------------
    def apply_manual(self, update: FilterUpdate) -> Turn:
        return self._apply(update, "")

    def reset(self) -> None:
        self.filters, self.offset, self.total, self.mostrados = SearchFilters(), 0, 0, []

    # -- paginación -----------------------------------------------------------------------
    def more(self) -> list[Listing]:
        self.offset += self.page_size
        nuevos = self.repo.search(self.filters, self.page_size, self.offset).items
        self.mostrados += nuevos
        return nuevos

    def _apply(self, update: FilterUpdate, avisos: str) -> Turn:
        self.filters = apply_update(self.filters, update)
        self.offset = 0
        result = self.repo.search(self.filters, self.page_size, 0)
        self.total = result.total
        self.mostrados = list(result.items)
        resumen = describe(self.filters)
        if result.total == 0:
            texto = f"No he encontrado pisos {resumen}."
            sug = sugerencias(self.repo, self.filters)
            if sug:
                texto += " Prueba a quitar " + "; ".join(
                    f"{lab} (saldrían {n:,})".replace(",", ".") for n, lab in sug) + "."
        else:
            n = result.total
            texto = (f"He encontrado **{n:,}** {'piso' if n == 1 else 'pisos'} ".replace(",", ".")
                     + f"{resumen}.")
            if n > self.page_size:
                texto += f" Te muestro los {self.page_size} primeros."
        if not self.filters.incluir_anomalos:
            ocultos = self.repo.count(self.filters.model_copy(update={"incluir_anomalos": True})) - result.total
            if ocultos:
                texto += (f" He ocultado {num(ocultos)} con un precio anómalo (muy por debajo de lo "
                          "estimado: suelen ser nudas propiedades o errores); dime «muéstrame también "
                          "los anómalos» si quieres verlos.")
        if avisos:
            texto += " " + avisos
        return Turn(texto=texto, filtros=self.filters, total=result.total,
                    items=result.items, buscado=True)
