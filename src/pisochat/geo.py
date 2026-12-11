"""Conocimiento geográfico de Madrid capital: distritos, barrios, zonas y alias.

Los nombres de barrio son los de idealista18 (134 barrios con anuncios). Este módulo lo
usan el extractor por reglas (para encontrar lugares en el texto) y la validación de la
salida de Claude (para normalizar nombres y detectar lugares que no existen en los datos).
"""
from __future__ import annotations

import re
import unicodedata


def norm(text: str) -> str:
    """Minúsculas, sin acentos (NFKD también convierte m² en m2), guiones a espacios."""
    t = unicodedata.normalize("NFKD", text.lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[-–—_]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


DISTRITOS = [
    "Centro", "Arganzuela", "Retiro", "Salamanca", "Chamartín", "Tetuán", "Chamberí",
    "Fuencarral-El Pardo", "Moncloa-Aravaca", "Latina", "Carabanchel", "Usera",
    "Puente de Vallecas", "Moratalaz", "Ciudad Lineal", "Hortaleza", "Villaverde",
    "Villa de Vallecas", "Vicálvaro", "San Blas-Canillejas", "Barajas",
]

BARRIOS_POR_DISTRITO: dict[str, list[str]] = {
    'Arganzuela': ['Acacias', 'Chopera', 'Delicias', 'Imperial', 'Legazpi', 'Palos de Moguer'],
    'Barajas': ['Aeropuerto', 'Alameda de Osuna', 'Campo de las Naciones-Corralejos', 'Casco Histórico de Barajas', 'Timón'],
    'Carabanchel': ['Abrantes', 'Buena Vista', 'Comillas', 'Opañel', 'Pau de Carabanchel', 'Puerta Bonita', 'San Isidro', 'Vista Alegre'],
    'Centro': ['Chueca-Justicia', 'Huertas-Cortes', 'Lavapiés-Embajadores', 'Malasaña-Universidad', 'Palacio', 'Sol'],
    'Chamartín': ['Bernabéu-Hispanoamérica', 'Castilla', 'Ciudad Jardín', 'El Viso', 'Nueva España', 'Prosperidad'],
    'Chamberí': ['Almagro', 'Arapiles', 'Gaztambide', 'Nuevos Ministerios-Ríos Rosas', 'Trafalgar', 'Vallehermoso'],
    'Ciudad Lineal': ['Atalaya', 'Colina', 'Concepción', 'Costillares', 'Pueblo Nuevo', 'Quintana', 'San Juan Bautista', 'San Pascual', 'Ventas'],
    'Fuencarral-El Pardo': ['Arroyo del Fresno', 'El Pardo', 'Fuentelarreina', 'La Paz', 'Las Tablas', 'Mirasierra', 'Montecarmelo', 'Peñagrande', 'Pilar', 'Tres Olivos - Valverde'],
    'Hortaleza': ['Apóstol Santiago', 'Canillas', 'Conde Orgaz-Piovera', 'Palomas', 'Pinar del Rey', 'Sanchinarro', 'Valdebebas - Valdefuentes', 'Virgen del Cortijo - Manoteras'],
    'Latina': ['Aluche', 'Campamento', 'Cuatro Vientos', 'Los Cármenes', 'Lucero', 'Puerta del Ángel', 'Águilas'],
    'Moncloa-Aravaca': ['Aravaca', 'Argüelles', 'Casa de Campo', 'Ciudad Universitaria', 'El Plantío', 'Valdemarín', 'Valdezarza'],
    'Moratalaz': ['Fontarrón', 'Horcajo', 'Marroquina', 'Media Legua', 'Pavones', 'Vinateros'],
    'Puente de Vallecas': ['Entrevías', 'Numancia', 'Palomeras Bajas', 'Palomeras sureste', 'Portazgo', 'San Diego'],
    'Retiro': ['Adelfas', 'Estrella', 'Ibiza', 'Jerónimos', 'Niño Jesús', 'Pacífico'],
    'Salamanca': ['Castellana', 'Fuente del Berro', 'Goya', 'Guindalera', 'Lista', 'Recoletos'],
    'San Blas-Canillejas': ['Amposta', 'Arcos', 'Canillejas', 'Hellín', 'Rejas', 'Rosas', 'Salvador', 'Simancas'],
    'Tetuán': ['Bellas Vistas', 'Berruguete', 'Cuatro Caminos', 'Cuzco-Castillejos', 'Valdeacederas', 'Ventilla-Almenara'],
    'Usera': ['12 de Octubre-Orcasur', 'Almendrales', 'Moscardó', 'Orcasitas', 'Pradolongo', 'San Fermín', 'Zofío'],
    'Vicálvaro': ['Ambroz', 'Casco Histórico de Vicálvaro', 'El Cañaveral - Los Berrocales', 'Valdebernardo - Valderribas'],
    'Villa de Vallecas': ['Casco Histórico de Vallecas', 'Ensanche de Vallecas - La Gavia', 'Santa Eugenia'],
    'Villaverde': ['Butarque', 'Los Rosales', 'Los Ángeles', 'San Andrés', 'San Cristóbal'],
}

BARRIO_A_DISTRITO = {b: d for d, bs in BARRIOS_POR_DISTRITO.items() for b in bs}
BARRIOS = sorted(BARRIO_A_DISTRITO)

# Zonas informales -> distritos. Son una convención de este proyecto (aproximada).
ZONAS: dict[str, list[str]] = {
    "norte": ["Fuencarral-El Pardo", "Chamartín", "Tetuán", "Hortaleza", "Barajas"],
    "sur": ["Usera", "Villaverde", "Carabanchel", "Latina", "Puente de Vallecas", "Villa de Vallecas"],
    "este": ["Ciudad Lineal", "San Blas-Canillejas", "Moratalaz", "Vicálvaro"],
    "oeste": ["Moncloa-Aravaca", "Latina"],
    "almendra central": ["Centro", "Arganzuela", "Retiro", "Salamanca", "Chamartín", "Tetuán", "Chamberí"],
}
_ALIAS_ZONAS = {"dentro de la m 30": "almendra central", "interior de la m 30": "almendra central",
                "almendra": "almendra central"}

# Lugares fuera de Madrid capital que la gente suele pedir: solo sirven para avisar.
FUERA_DE_MADRID = [
    "Getafe", "Leganés", "Alcobendas", "Pozuelo de Alarcón", "Pozuelo", "Las Rozas", "Móstoles",
    "Alcalá de Henares", "Fuenlabrada", "Alcorcón", "Majadahonda", "Boadilla del Monte", "Boadilla",
    "Torrejón de Ardoz", "Torrejón", "Rivas-Vaciamadrid", "Rivas", "Parla", "Tres Cantos",
    "San Sebastián de los Reyes", "Sanse", "Coslada", "Valdemoro", "Aranjuez", "Collado Villalba",
    "Segovia", "Toledo", "Guadalajara", "Barcelona", "Valencia", "Sevilla", "Málaga", "Bilbao",
    "Zaragoza",
]

# Alias de distrito: lo que dice la gente -> distritos
_ALIAS_DISTRITOS: dict[str, list[str]] = {
    "vallecas": ["Puente de Vallecas", "Villa de Vallecas"],
    "moncloa": ["Moncloa-Aravaca"], "fuencarral": ["Fuencarral-El Pardo"],
    "san blas": ["San Blas-Canillejas"], "ciudad lineal": ["Ciudad Lineal"],
    "barrio de salamanca": ["Salamanca"],
    "en el centro": ["Centro"], "en pleno centro": ["Centro"], "zona centro": ["Centro"],
    "distrito centro": ["Centro"], "madrid centro": ["Centro"], "centro de madrid": ["Centro"],
}
# Alias de barrio: nombres populares -> barrios de idealista18
_ALIAS_BARRIOS: dict[str, list[str]] = {
    "malasana": ["Malasaña-Universidad"], "chueca": ["Chueca-Justicia"],
    "lavapies": ["Lavapiés-Embajadores"], "huertas": ["Huertas-Cortes"],
    "barrio de las letras": ["Huertas-Cortes"], "las letras": ["Huertas-Cortes"],
    # «La Latina» popular está en el distrito Centro, no en el distrito Latina.
    "la latina": ["Palacio", "Lavapiés-Embajadores"],
    "sanchinarro": ["Sanchinarro"], "valdebebas": ["Valdebebas - Valdefuentes"],
    "manoteras": ["Virgen del Cortijo - Manoteras"], "la gavia": ["Ensanche de Vallecas - La Gavia"],
    "ensanche de vallecas": ["Ensanche de Vallecas - La Gavia"],
    "pau de vallecas": ["Ensanche de Vallecas - La Gavia"],
    "el canaveral": ["El Cañaveral - Los Berrocales"], "valderribas": ["Valdebernardo - Valderribas"],
    "valdebernardo": ["Valdebernardo - Valderribas"], "bernabeu": ["Bernabéu-Hispanoamérica"],
    "nuevos ministerios": ["Nuevos Ministerios-Ríos Rosas"], "rios rosas": ["Nuevos Ministerios-Ríos Rosas"],
    "conde de orgaz": ["Conde Orgaz-Piovera"], "piovera": ["Conde Orgaz-Piovera"],
    "tres olivos": ["Tres Olivos - Valverde"], "orcasur": ["12 de Octubre-Orcasur"],
    "campo de las naciones": ["Campo de las Naciones-Corralejos"],
    "castillejos": ["Cuzco-Castillejos"], "almenara": ["Ventilla-Almenara"],
    "ventilla": ["Ventilla-Almenara"], "las aguilas": ["Águilas"],
}

# Barrios que son también palabras corrientes: en texto libre solo cuentan si van detrás de
# «en», «por», «barrio de»… («la lista de pisos» no es el barrio de Lista).
_AMBIGUOS = {
    "sol", "lista", "imperial", "palacio", "estrella", "colina", "pilar", "castilla", "castellana",
    "rosas", "salvador", "concepcion", "atalaya", "ibiza", "pacifico", "universidad", "justicia",
    "cortes", "acacias", "delicias", "arcos", "lucero", "comillas", "ventas", "quintana",
    "palomas", "goya", "recoletos", "trafalgar", "12 de octubre", "aeropuerto", "la paz",
    "los angeles", "san isidro", "aguilas", "concepcion", "amposta", "castellana",
}
_PREFIJO = r"(?:\ben|\bpor|\bbarrio(?: de)?|\bzona(?: de)?|\bcerca de|\bjunto a)\s+"


def _claves_barrio() -> dict[str, list[str]]:
    claves: dict[str, list[str]] = {}
    for b in BARRIOS:
        claves.setdefault(norm(b), [b])
        if "-" in b:  # «Chueca-Justicia» -> también «chueca» y «justicia»
            for parte in re.split(r"\s*-\s*", b):
                if len(parte) > 3:
                    claves.setdefault(norm(parte), [b])
    claves.update({norm(k): v for k, v in _ALIAS_BARRIOS.items()})
    return claves


_BAR_BY_NORM = _claves_barrio()
_DIS_BY_NORM = {norm(d): [d] for d in DISTRITOS if d != "Centro"} | {
    norm(k): v for k, v in _ALIAS_DISTRITOS.items()}
# Un nombre que es a la vez barrio y parte de distrito («Aravaca», «El Pardo», «Canillejas»)
# se interpreta como barrio, que es lo más concreto.
for _k in list(_DIS_BY_NORM):
    if _k in _BAR_BY_NORM and _k not in {norm(d) for d in DISTRITOS}:
        del _DIS_BY_NORM[_k]
_DIS_CANON = {norm(d): d for d in DISTRITOS}
_FUERA_BY_NORM = {norm(f): f for f in FUERA_DE_MADRID}

_ZONE_RE = re.compile(
    r"(?:zona|por el|en el|al|hacia el|en la zona)\s+(norte|sur|este|oeste)\b(?:\s+de madrid)?"
    r"|(almendra central|almendra|dentro de la m 30|interior de la m 30)"
)


def _boundary(term: str) -> str:
    return rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])"


def find_places(text: str) -> tuple[list[str], list[str], list[str]]:
    """Detecta lugares en texto libre. Devuelve (distritos, barrios, lugares fuera de Madrid)."""
    t = norm(text)
    distritos: list[str] = []
    barrios: list[str] = []
    fuera: list[str] = []

    for m in _ZONE_RE.finditer(t):
        z = m.group(1) or _ALIAS_ZONAS.get(m.group(2), m.group(2))
        distritos.extend(ZONAS[z])
    t = _ZONE_RE.sub(" ", t)

    cands: list[tuple[str, str, object]] = [(k, "f", v) for k, v in _FUERA_BY_NORM.items()]
    cands += [(k, "b", v) for k, v in _BAR_BY_NORM.items()]
    cands += [(k, "d", v) for k, v in _DIS_BY_NORM.items()]
    cands.sort(key=lambda c: -len(c[0]))  # primero lo más largo
    found: list[tuple[int, str, object]] = []
    for key, kind, value in cands:
        pat = _boundary(key)
        if kind == "b" and key in _AMBIGUOS:
            pat = _PREFIJO + "(" + pat + ")"
        for m in re.finditer(pat, t):
            s, e = (m.start(1), m.end(1)) if m.lastindex else (m.start(), m.end())
            found.append((s, kind, value))
            t = t[:s] + " " * (e - s) + t[e:]  # se tapa para que no vuelva a coincidir
    for _, kind, value in sorted(found, key=lambda x: x[0]):
        if kind == "b":
            barrios.extend(value)  # type: ignore[arg-type]
        elif kind == "d":
            distritos.extend(value)  # type: ignore[arg-type]
        else:
            fuera.append(str(value))
    return _uniq(distritos), _uniq(barrios), _uniq(fuera)


def _uniq(xs: list[str]) -> list[str]:
    return list(dict.fromkeys(xs))


def canonicalize(distritos: list[str], barrios: list[str], zonas: list[str]
                 ) -> tuple[tuple[list[str], list[str]], list[str]]:
    """Normaliza nombres que llegan de fuera (p. ej. de Claude).

    Devuelve ((distritos, barrios), desconocidos). Las zonas se convierten en distritos y
    un nombre puesto en la lista equivocada (un barrio como distrito) se recoloca.
    """
    dis: list[str] = []
    bar: list[str] = []
    unknown: list[str] = []
    for n in [*distritos, *barrios]:
        k = norm(n)
        if k in _DIS_CANON:
            dis.append(_DIS_CANON[k])
        elif k in _BAR_BY_NORM:
            bar.extend(_BAR_BY_NORM[k])
        elif k in _DIS_BY_NORM:
            dis.extend(_DIS_BY_NORM[k])
        else:
            unknown.append(n)
    for z in zonas:
        k = _ALIAS_ZONAS.get(norm(z), norm(z))
        if k in ZONAS:
            dis.extend(ZONAS[k])
        elif k in ("centro", "zona centro"):
            dis.append("Centro")
        else:
            unknown.append(z)
    return (_uniq(dis), _uniq(bar)), unknown
