"""Fuente de datos sintética: anuncios FICTICIOS de la Comunidad de Madrid.

Sirve para desarrollar y evaluar todo el sistema sin depender de datos de terceros.
Los precios siguen órdenes de magnitud plausibles por municipio y distrito, pero NO
son datos reales. Las URL apuntan a example.com a propósito: en una fuente real
serían el enlace al anuncio original.
"""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Iterator

from ..geo import DISTRITOS, MUNICIPIOS
from ..schema import Listing
from .base import ListingSource

_CALLES = [
    "Calle Mayor", "Calle del Sol", "Avenida de la Constitución", "Calle Real", "Calle Alcalá",
    "Paseo de los Olmos", "Calle de la Paz", "Avenida de Europa", "Calle del Pino", "Calle Toledo",
    "Plaza de España", "Calle San Isidro", "Avenida de América", "Calle de las Flores",
    "Calle Goya", "Paseo del Prado", "Calle Segovia", "Calle del Río", "Calle Libertad",
]
_ADJ = ["luminoso", "tranquilo", "reformado", "exterior", "con vistas despejadas", "muy soleado",
        "recién pintado", "con buena distribución", "en zona bien comunicada"]
_CERCA = ["junto a una parada de metro", "cerca de Cercanías", "a pocos minutos de colegios",
          "junto a parques y zonas verdes", "rodeado de comercios y supermercados",
          "con autobuses a la puerta", "cerca de centros de salud"]


class SyntheticSource(ListingSource):
    name = "synthetic"

    def __init__(self, n: int = 3000, seed: int = 42, today: date | None = None):
        self.n = n
        self.seed = seed
        self.today = today or date.today()

    def fetch(self) -> Iterator[Listing]:
        rng = random.Random(self.seed)
        names = list(MUNICIPIOS)
        weights = [MUNICIPIOS[m].weight for m in names]
        for i in range(self.n):
            place = MUNICIPIOS[rng.choices(names, weights)[0]]
            distrito = None
            lat, lon = place.lat, place.lon
            factor = 1.0
            if place.name == "Madrid":
                distrito = rng.choice(list(DISTRITOS))
                lat, lon, factor = DISTRITOS[distrito]
            lat += rng.gauss(0, 0.006)
            lon += rng.gauss(0, 0.008)

            operacion = "alquiler" if rng.random() < 0.72 else "venta"
            sup = int(max(28, min(200, rng.triangular(30, 150, 62))))
            hab = max(1, min(6, round((sup - 22) / 22) + rng.choice([-1, 0, 0, 1])))
            banos = 1 if sup < 70 else (2 if sup < 140 else rng.choice([2, 3]))
            suburbano = place.name != "Madrid"
            ascensor = rng.random() < 0.68
            terraza = rng.random() < 0.30
            garaje = rng.random() < (0.45 if suburbano else 0.28)
            amueblado = rng.random() < (0.35 if operacion == "alquiler" else 0.08)
            mascotas = operacion == "alquiler" and rng.random() < 0.45
            planta = rng.randint(0, 8 if ascensor else 3)

            base = place.rent_m2 if operacion == "alquiler" else place.sale_m2
            m2 = base * factor * rng.lognormvariate(0, 0.12) * (75 / sup) ** 0.15
            m2 *= 1 + 0.04 * ascensor + 0.06 * terraza + 0.05 * garaje
            if operacion == "alquiler":
                m2 *= 1 + 0.03 * amueblado
                precio = int(round(sup * m2 / 10) * 10)
            else:
                precio = int(round(sup * m2 / 1000) * 1000)

            if sup < 42:
                tipo = "Estudio"
            elif planta >= 6 and terraza and rng.random() < 0.5:
                tipo = "Ático"
            else:
                tipo = rng.choice(["Piso", "Piso", "Piso", "Apartamento", "Dúplex"])
            lugar = f"{distrito}, Madrid" if distrito else place.name
            titulo = f"{tipo} en {rng.choice(_CALLES)}, {lugar}"

            extras = [t for t, ok in (("terraza", terraza), ("ascensor", ascensor),
                                       ("plaza de garaje", garaje)) if ok]
            desc = f"{tipo} {rng.choice(_ADJ)} de {sup} m² con {hab} habitaciones y {banos} baño"
            desc += "s" if banos > 1 else ""
            desc += f", {rng.choice(_CERCA)}."
            if extras:
                desc += " Incluye " + ", ".join(extras) + "."
            if amueblado:
                desc += " Se entrega amueblado."
            if mascotas:
                desc += " Se admiten mascotas."

            ext = f"SYN{i:06d}"
            yield Listing(
                source=self.name, external_id=ext, operacion=operacion, titulo=titulo,
                municipio=place.name, distrito=distrito, zona=place.zona,
                lat=round(lat, 5), lon=round(lon, 5), precio=precio, superficie_m2=sup,
                habitaciones=hab, banos=banos, planta=planta, ascensor=ascensor,
                terraza=terraza, garaje=garaje, amueblado=amueblado, mascotas=mascotas,
                descripcion=desc, url=f"https://www.example.com/inmueble/{ext}",
                publicado=self.today - timedelta(days=rng.randint(0, 45)),
            )
