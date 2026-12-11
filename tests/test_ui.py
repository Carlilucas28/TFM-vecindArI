"""Tests de las piezas visuales: SVG bien formado y HTML escapado en todos los casos."""
import itertools
import xml.etree.ElementTree as ET

from pisochat import ui
from pisochat.schema import Listing

BASE = dict(source="t", external_id="x1", titulo="Piso <b>en</b> Chamberí", distrito="Chamberí",
            barrio="Trafalgar", lat=40.43, lon=-3.70, precio=300_000, precio_m2=4000,
            precio_rel_barrio=1.0, precio_estimado=400_000, precio_rel_modelo=0.75,
            superficie_m2=75, habitaciones=2, banos=1, dist_centro_km=2.0, dist_metro_km=0.2,
            periodo=201806)


def test_fachada_svg_bien_formada_en_casos_limite():
    for planta, atico, estado in itertools.product((None, -1, 0, 1, 5, 14), (False, True),
                                                   ("obra nueva", "buen estado", "a reformar")):
        l = Listing(**BASE, planta=planta, atico=atico, estado=estado, terraza=True, jardin=True)
        ET.fromstring(ui.fachada_svg(l))  # lanza si el SVG no es XML válido


def test_tarjeta_escapa_texto_y_muestra_chollo():
    l = Listing(**BASE, planta=3)
    html = ui.card_imagen_html(1, l) + ui.card_cuerpo_html(l)
    assert "<b>en</b>" not in html and "&lt;b&gt;" in html
    assert "Chollo −25 %" in html and "25 % por debajo" in html


def test_medidor_sin_estimacion_y_anomalo():
    assert ui.medidor_precio(Listing(**{**BASE, "precio_estimado": None, "precio_rel_modelo": None})) == ""
    assert "nuda propiedad" in ui.medidor_precio(Listing(**{**BASE, "precio_rel_modelo": 0.5}))


def test_mapas_se_construyen():
    pisos = [Listing(**{**BASE, "external_id": f"p{i}", "lat": 40.42 + i / 100}) for i in range(3)]
    deck = ui.mapa_pisos(pisos, zonas=["Chamberí"])
    assert '"radiusUnits": "pixels"' in deck.to_json()  # no una expresión "@@=pixels"
    assert ui.mapa_precios({"Trafalgar": 4000.0, "Arapiles": 5000.0, "Gaztambide": 4500.0}) is not None
