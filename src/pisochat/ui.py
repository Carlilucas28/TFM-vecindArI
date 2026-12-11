"""Piezas visuales de la interfaz: iconos, ilustraciones, tarjetas de piso y mapas.

Todo son funciones puras que devuelven HTML/SVG o un `pydeck.Deck`, para que `app.py` solo
se ocupe del flujo de la aplicación. Los datos de idealista18 no traen fotos, así que cada
anuncio se ilustra con una fachada dibujada a partir de sus propios datos (planta, ático,
estado, distrito…): no es una foto, pero sí es *su* edificio esquemático.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
from functools import lru_cache
from pathlib import Path
from typing import Iterable, Optional

from pisochat.dialogue import eur, num
from pisochat.geo import DISTRITOS
from pisochat.schema import Listing

GEOJSON = Path(__file__).resolve().parents[2] / "data" / "barrios_madrid.geojson"
CARTO_LIGHT = "https://basemaps.cartocdn.com/gl/positron-gl-style/style.json"

NAVY, CORAL = "#1B2440", "#E2583E"
_e = html.escape

# ----------------------------------------------------------------------------- iconos
# Trazos de 24×24 en línea (stroke), del mismo grosor, para que todo el UI respire igual.
_ICON_PATHS = {
    "cama": '<path d="M3 18v-6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v6"/><path d="M3 18h18M3 21v-3m18 3v-3"/>'
            '<path d="M6 10V7a1 1 0 0 1 1-1h4a1 1 0 0 1 1 1v3"/>',
    "superficie": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 9h4M3.5 15h4M9 3.5v4M15 3.5v4"/>',
    "bano": '<path d="M4 12h16v3a5 5 0 0 1-5 5H9a5 5 0 0 1-5-5z"/><path d="M6 12V5a2 2 0 0 1 4 0"/>'
            '<path d="M7 20l-1 2m11-2 1 2"/>',
    "planta": '<path d="M4 20h4v-4h4v-4h4V8h4"/><path d="M4 20h16"/>',
    "ascensor": '<rect x="5" y="3" width="14" height="18" rx="2"/><path d="m9 9 3-3 3 3M9 15l3 3 3-3"/>',
    "metro": '<rect x="5" y="3" width="14" height="14" rx="4"/><path d="M5 11h14M9 21l1.5-4m4.5 4-1.5-4"/>'
             '<circle cx="9" cy="14" r=".6" fill="currentColor"/><circle cx="15" cy="14" r=".6" fill="currentColor"/>',
    "pin": '<path d="M12 21s-7-6.1-7-11.5a7 7 0 0 1 14 0C19 14.9 12 21 12 21z"/><circle cx="12" cy="9.5" r="2.5"/>',
    "calendario": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17M8 3v4m8-4v4"/>',
    "llave": '<circle cx="8" cy="15" r="4"/><path d="m11 12 8-8m-3 3 2 2m-4 0 1.5 1.5"/>',
    "chispa": '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 17l.7 1.8 1.8.7-1.8.7L19 22l-.7-1.8-1.8-.7 1.8-.7z"/>',
    "buscar": '<circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/>',
    "etiqueta": '<path d="M3 12V4.5A1.5 1.5 0 0 1 4.5 3H12l9 9-9 9z"/><circle cx="7.5" cy="7.5" r="1.3"/>',
    "grafica": '<path d="M4 20V10m6 10V4m6 16v-7m5 7H3"/>',
    "mensaje": '<path d="M4 5h16v11H9l-5 4z"/>',
    "filtro": '<path d="M4 5h16l-6 7.5V19l-4 2v-8.5z"/>',
    "cerebro": '<path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 2 5 3 3 0 0 0 3 3h0V4z"/>'
               '<path d="M15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-2 5 3 3 0 0 1-3 3h0V4z"/>',
    "base_datos": '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.5"/><path d="M4.5 5.5v13c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5v-13"/>'
                  '<path d="M4.5 12c0 1.4 3.4 2.5 7.5 2.5s7.5-1.1 7.5-2.5"/>',
}


def icono(nombre: str, size: int = 16, stroke: float = 1.8, cls: str = "va-i") -> str:
    return (f'<svg class="{cls}" width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="{stroke}" stroke-linecap="round" '
            f'stroke-linejoin="round" aria-hidden="true">{_ICON_PATHS[nombre]}</svg>')


def logo_html(sub: str = "", grande: bool = False) -> str:
    """Isotipo (tejado + bocadillo de chat) y logotipo «vecindArI»."""
    s = 40 if grande else 32
    marca = f"""<svg width="{s}" height="{s}" viewBox="0 0 40 40" aria-hidden="true">
<rect width="40" height="40" rx="11" fill="{NAVY}"/>
<path d="M9 21.5 20 12l11 9.5" fill="none" stroke="{CORAL}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>
<path d="M13 20.5V29a1.5 1.5 0 0 0 1.5 1.5h6.2l3.3 3v-3h1.5A1.5 1.5 0 0 0 27 29v-8.5" fill="none" stroke="#fff" stroke-width="2.6" stroke-linejoin="round"/>
</svg>"""
    sub_html = f'<div class="va-logo-sub">{_e(sub)}</div>' if sub else ""
    return (f'<div class="va-brand">{marca}<div><div class="va-logo">vecind<span>A</span>r<span>I</span></div>'
            f'{sub_html}</div></div>')


# ----------------------------------------------------------------------------- fachadas
# Colores de fachada madrileños (revoco, ladrillo, piedra) y cielos suaves por distrito.
_FACHADAS = ["#E9D6BA", "#D9B07A", "#C9785B", "#B9634A", "#E3C2AE", "#D6CCBE", "#C8CFB6",
             "#E5CDA0", "#CF9A7E", "#D8C3A5"]
_CIELOS = [("#FBE9E1", "#F6F2EC"), ("#E8EEF6", "#F6F2EC"), ("#F4EBDD", "#FBF8F3"),
           ("#EDE7F3", "#F6F2EC"), ("#E5F0EA", "#F7F4EE")]


def _semilla(texto: str) -> int:
    return int(hashlib.md5(texto.encode()).hexdigest()[:8], 16)


def fachada_svg(l: Listing) -> str:
    """Dibuja el edificio del anuncio (formato vertical), con su planta resaltada en coral."""
    s = _semilla(l.external_id)
    di = DISTRITOS.index(l.distrito) if l.distrito in DISTRITOS else s
    nueva, reformar = l.estado == "obra nueva", l.estado == "a reformar"
    fachada = "#F1EEE8" if nueva else ("#CFC7BB" if reformar else _FACHADAS[(di + s % 3) % len(_FACHADAS)])
    cielo_a, cielo_b = _CIELOS[di % len(_CIELOS)]
    tinta = NAVY

    planta = l.planta if l.planta is not None else 1
    if l.atico:
        pisos = max(4, min(9, planta + 1 if planta > 0 else 6))
        h_idx = pisos - 1
    else:
        pisos = max(4, min(9, (planta if planta > 0 else 1) + 2 + s % 2))
        h_idx = 0 if planta <= 0 else min(planta, pisos - 2)

    W, H, suelo = 200, 250, 236
    fh = min(25.0, 182 / pisos)
    bx, bw = 26, 124
    top = suelo - fh * pisos
    cuerpo_top = top + (fh if l.atico else 0)
    o = [f'<svg viewBox="0 0 {W} {H}" preserveAspectRatio="xMidYMax slice" role="img" '
         f'aria-label="Ilustración esquemática del edificio">',
         f'<defs><linearGradient id="c{s}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{cielo_a}"/>'
         f'<stop offset="1" stop-color="{cielo_b}"/></linearGradient>'
         f'<radialGradient id="g{s}"><stop offset="0" stop-color="#FFB38F" stop-opacity=".85"/>'
         f'<stop offset="1" stop-color="#FFB38F" stop-opacity="0"/></radialGradient></defs>',
         f'<rect width="{W}" height="{H}" fill="url(#c{s})"/>',
         f'<circle cx="{40 + s % 50}" cy="{30 + s % 14}" r="13" fill="#F2B59F" opacity=".5"/>']
    # edificios vecinos
    for x, w, hh, op in ((-6, 36, 120 + s % 40, .13), (178, 40, 100 + s % 50, .10)):
        o.append(f'<rect x="{x}" y="{suelo - hh}" width="{w}" height="{hh}" fill="{tinta}" opacity="{op}"/>')
    # cuerpo, cornisa y zócalo
    o.append(f'<rect x="{bx}" y="{cuerpo_top:.1f}" width="{bw}" height="{suelo - cuerpo_top:.1f}" fill="{fachada}" '
             f'stroke="{tinta}" stroke-opacity=".14"/>')
    o.append(f'<rect x="{bx - 5}" y="{cuerpo_top - 5:.1f}" width="{bw + 10}" height="6" rx="1.5" fill="{tinta}" '
             f'opacity="{.55 if nueva else .78}"/>')
    if not nueva:
        o.append(f'<rect x="{bx}" y="{suelo - fh:.1f}" width="{bw}" height="{fh:.1f}" fill="{tinta}" opacity=".09"/>')
        for f in range(1, pisos - (1 if l.atico else 0)):  # impostas entre plantas
            o.append(f'<path d="M{bx} {suelo - fh * f:.1f}h{bw}" stroke="{tinta}" stroke-opacity=".08"/>')

    cols, vw = 3, (22 if not nueva else 30)
    paso = bw / cols
    for f in range(pisos):
        y0 = suelo - fh * (f + 1)
        mio = f == h_idx
        col = CORAL if mio else tinta
        if l.atico and f == pisos - 1:  # ático retranqueado con terraza
            ax, aw = bx + 18, bw - 36
            if mio:
                o.append(f'<ellipse cx="{bx + bw / 2}" cy="{y0 + fh / 2:.1f}" rx="{bw * .6:.1f}" ry="{fh * 1.2:.1f}" fill="url(#g{s})"/>')
            o.append(f'<rect x="{ax}" y="{y0 + 3:.1f}" width="{aw}" height="{fh - 3:.1f}" fill="{fachada}" stroke="{tinta}" stroke-opacity=".15"/>')
            o.append(f'<rect x="{ax - 4}" y="{y0:.1f}" width="{aw + 8}" height="4" rx="1" fill="{tinta}" opacity=".75"/>')
            for k in range(2):
                wx = ax + 8 + k * (aw - 16) / 2
                o.append(f'<rect x="{wx + 2:.1f}" y="{y0 + 8:.1f}" width="{(aw - 16) / 2 - 4:.1f}" height="{fh - 11:.1f}" rx="1.5" '
                         f'fill="{col}" opacity="{.95 if mio else .55}"/>')
            o.append(f'<path d="M{bx + 2} {y0 + fh - 1:.1f}h{bw - 4}" stroke="{col}" stroke-width="1.6" opacity=".8"/>')
            for px in (bx + 9, bx + bw - 9):
                o.append(f'<circle cx="{px}" cy="{y0 + fh - 6:.1f}" r="5.5" fill="#5E8C61"/>')
        else:
            if mio:
                o.append(f'<ellipse cx="{bx + bw / 2}" cy="{y0 + fh / 2:.1f}" rx="{bw * .62:.1f}" ry="{fh * 1.2:.1f}" fill="url(#g{s})"/>')
            for c in range(cols):
                wx = bx + c * paso + (paso - vw) / 2
                if f == 0 and c == 1:  # portal con arco
                    dw, dy = vw + 4, y0 + 3
                    o.append(f'<path d="M{wx - 2:.1f} {suelo}V{dy + dw / 2:.1f}a{dw / 2:.1f} {dw / 2:.1f} 0 0 1 {dw:.1f} 0V{suelo}z" '
                             f'fill="{col}" opacity="{.9 if mio else .8}"/>')
                    continue
                vy, vh = y0 + fh * .2, fh * .6
                if nueva:
                    o.append(f'<rect x="{wx:.1f}" y="{vy:.1f}" width="{vw}" height="{vh:.1f}" fill="{CORAL if mio else "#9DB4D6"}" '
                             f'opacity="{.95 if mio else .85}"/>')
                    continue
                o.append(f'<rect x="{wx:.1f}" y="{vy:.1f}" width="{vw}" height="{vh:.1f}" rx="1.5" fill="{col}" '
                         f'opacity="{.95 if mio else .5}"/>')
                o.append(f'<path d="M{wx + vw / 2:.1f} {vy:.1f}v{vh:.1f}" stroke="{fachada}" stroke-width="1.2" opacity=".8"/>')
                if f > 0:  # balcón de forja
                    by = vy + vh
                    o.append(f'<path d="M{wx - 3:.1f} {by:.1f}h{vw + 6}M{wx - 3:.1f} {by - 5:.1f}h{vw + 6}" stroke="{col}" '
                             f'stroke-width="{1.6 if mio else 1.1}" opacity="{1 if mio else .55}"/>')
                    for k in range(5):
                        o.append(f'<path d="M{wx - 3 + k * (vw + 6) / 4:.1f} {by - 5:.1f}v5" stroke="{col}" stroke-width=".9" '
                                 f'opacity="{1 if mio else .45}"/>')
                    if mio and l.terraza and c == cols - 1:
                        o.append(f'<circle cx="{wx + vw - 2:.1f}" cy="{by - 8:.1f}" r="4.5" fill="#5E8C61"/>')
        if mio:  # marcador lateral con la planta
            my = y0 + fh / 2
            etiqueta = "Át." if l.atico else ("Bajo" if planta == 0 else ("Sót." if planta < 0 else f"{planta}ª"))
            ancho = 30 if len(etiqueta) > 3 else 24
            o.append(f'<path d="M{bx + bw + 2} {my:.1f}l6-5v10z" fill="{CORAL}"/>')
            o.append(f'<rect x="{bx + bw + 7}" y="{my - 9:.1f}" width="{ancho}" height="18" rx="9" fill="{CORAL}"/>')
            o.append(f'<text x="{bx + bw + 7 + ancho / 2}" y="{my + 3.8:.1f}" text-anchor="middle" font-size="10" '
                     f'font-weight="700" fill="#fff" font-family="Plus Jakarta Sans, sans-serif">{etiqueta}</text>')
    if l.jardin or s % 3 == 0:  # árbol de calle
        o.append(f'<circle cx="18" cy="{suelo - 22}" r="12" fill="#6E9A6F"/>'
                 f'<rect x="16.5" y="{suelo - 12}" width="3" height="12" fill="#5B4636"/>')
    o.append(f'<rect y="{suelo}" width="{W}" height="{H - suelo}" fill="#DCD5CA"/>')
    o.append(f'<path d="M0 {suelo}h{W}" stroke="{tinta}" stroke-opacity=".22"/></svg>')
    return "".join(o)


# ----------------------------------------------------------------------------- tarjeta
def _planta_txt(p: Optional[int]) -> str:
    if p is None:
        return ""
    return {-1: "Semisótano", 0: "Bajo"}.get(p, f"Planta {p}ª" if p > 0 else "Sótano")


def dist_txt(km: float) -> str:
    return f"{km * 1000:.0f} m" if km < 1 else f"{km:.1f} km".replace(".", ",")


def badges(l: Listing) -> list[tuple[str, str]]:
    b: list[tuple[str, str]] = []
    rel = l.precio_rel_modelo
    if rel is not None and rel < 0.6:
        b.append(("Precio anómalo", "red"))
    elif rel is not None and rel <= 0.85:
        b.append((f"Chollo −{round((1 - rel) * 100)} %", "green"))
    if l.estado == "obra nueva":
        b.append(("Obra nueva", "coral"))
    if l.atico:
        b.append(("Ático", "navy"))
    elif l.duplex:
        b.append(("Dúplex", "navy"))
    return b[:3]


def medidor_precio(l: Listing) -> str:
    """Barra que sitúa el precio pedido respecto al valor que estima el modelo (−40 %…+40 %)."""
    if not l.precio_estimado:
        return ""
    rel = l.precio_rel_modelo or (l.precio / l.precio_estimado)
    d = (rel - 1) * 100
    pos = max(0.0, min(100.0, (d + 40) / 80 * 100))
    if rel < 0.6:
        cls, txt = "warn", f"{-d:.0f} % por debajo · ¿nuda propiedad?"
    elif d <= -10:
        cls, txt = "good", f"{-d:.0f} % por debajo"
    elif d >= 10:
        cls, txt = "bad", f"{d:.0f} % por encima"
    else:
        cls, txt = "ok", "En línea con su valor"
    return f"""
<div class="va-meter {cls}">
  <div class="va-meter-top"><span>Valor estimado <b>{eur(l.precio_estimado)}</b></span><span class="va-meter-txt">{_e(txt)}</span></div>
  <div class="va-meter-bar"><i style="left:{pos:.1f}%"></i></div>
  <div class="va-meter-scale"><span>Barato</span><span>Justo</span><span>Caro</span></div>
</div>"""


def card_imagen_html(n: int, l: Listing) -> str:
    chips = "".join(f'<span class="va-badge va-b-{c}">{_e(t)}</span>' for t, c in badges(l))
    return (f'<div class="va-img">{fachada_svg(l)}<div class="va-badges">{chips}</div>'
            f'<span class="va-num">{n}</span><span class="va-sinfoto">Ilustración · sin fotos</span></div>')


def card_cuerpo_html(l: Listing) -> str:
    planta = " ".join(x for x in (_planta_txt(l.planta), "ext." if l.exterior else "int.") if x)
    feats = [("cama", f"{l.habitaciones} hab."), ("superficie", f"{l.superficie_m2} m²"),
             ("bano", f"{l.banos} baño{'s' if l.banos > 1 else ''}"), ("planta", planta)]
    if l.ascensor:
        feats.append(("ascensor", "Ascensor"))
    tags = [t for t, ok in (("Terraza", l.terraza), ("Garaje", l.garaje), ("Piscina", l.piscina),
                             ("Portero", l.portero), ("Jardín", l.jardin), ("Trastero", l.trastero),
                             ("Aire acond.", l.aire_acondicionado)) if ok]
    trimestre = {3: 1, 6: 2, 9: 3, 12: 4}.get(l.periodo % 100, "?")
    meta = [("metro", f"Metro {dist_txt(l.dist_metro_km)}"), ("pin", f"{dist_txt(l.dist_centro_km)} de Sol")]
    if l.anio_construccion:
        meta.append(("llave", f"Año {l.anio_construccion}"))
    meta.append(("calendario", f"{l.estado.capitalize()} · T{trimestre} {l.periodo // 100}"))
    feats_html = "".join(f'<span>{icono(i, 17)}{_e(t)}</span>' for i, t in feats)
    tags_html = "".join(f'<span class="va-tag">{_e(t)}</span>' for t in tags)
    meta_html = "".join(f'<span>{icono(i, 14)}{_e(t)}</span>' for i, t in meta)
    return f"""
<div class="va-body">
  <div class="va-price-row"><div class="va-price">{eur(l.precio)}</div><span class="va-pm2">{num(l.precio_m2)} €/m²</span></div>
  <div class="va-title">{_e(l.titulo)}<span>{_e(l.distrito)}</span></div>
  <div class="va-feats">{feats_html}</div>
  {f'<div class="va-tags">{tags_html}</div>' if tags else ''}
  {medidor_precio(l)}
  <div class="va-meta">{meta_html}</div>
</div>"""


# ----------------------------------------------------------------------------- ilustraciones
def skyline_svg() -> str:
    """Silueta genérica de ciudad (sin edificios reconocibles) para la portada."""
    rnd = _semilla("vecindari-madrid")
    xs, out = 0, []
    while xs < 1200:
        w = 34 + (rnd % 46)
        rnd = (rnd * 1103515245 + 12345) & 0x7FFFFFFF
        h = 26 + (rnd % 70)
        rnd = (rnd * 1103515245 + 12345) & 0x7FFFFFFF
        out.append(f'<rect x="{xs}" y="{120 - h}" width="{w - 3}" height="{h}" rx="2"/>')
        if rnd % 4 == 0:
            out.append(f'<path d="M{xs} {120 - h}l{(w - 3) / 2:.0f} -12 {(w - 3) / 2:.0f} 12z"/>')
        xs += w
    return ('<svg class="va-skyline" viewBox="0 0 1200 120" preserveAspectRatio="none" aria-hidden="true">'
            f'<g fill="#fff" opacity=".07">{"".join(out)}</g></svg>')


def ranking_html(filas: list[dict], titulo: str, clase: str) -> str:
    vmax = max(r["eur_m2"] for r in filas) if filas else 1
    vmax = max(vmax, 1)
    items = "".join(
        f'<li><span class="va-rk-n">{_e(r["distrito"])}</span>'
        f'<span class="va-rk-bar"><i style="width:{100 * r["eur_m2"] / vmax:.0f}%"></i></span>'
        f'<b>{num(r["eur_m2"])} €</b></li>' for r in filas)
    return f'<div class="va-rk {clase}"><h4>{_e(titulo)}</h4><ul>{items}</ul></div>'


# ----------------------------------------------------------------------------- mapas
@lru_cache(maxsize=1)
def _geojson() -> dict:
    return json.loads(GEOJSON.read_text(encoding="utf-8")) if GEOJSON.exists() else {}


_ESCALA = [(246, 236, 222), (243, 205, 176), (234, 160, 128), (226, 88, 62), (150, 62, 72), (43, 56, 102)]


def _color_escala(t: float) -> list[int]:
    t = max(0.0, min(1.0, t)) * (len(_ESCALA) - 1)
    i = min(int(t), len(_ESCALA) - 2)
    f = t - i
    a, b = _ESCALA[i], _ESCALA[i + 1]
    return [round(a[k] + (b[k] - a[k]) * f) for k in range(3)]


def escala_css() -> str:
    paradas = ", ".join(f"rgb{c}" for c in _ESCALA)
    return f"linear-gradient(90deg, {paradas})"


def mapa_precios(eur_m2_barrio: dict[str, float]):
    """Coropletas de €/m² por barrio (portada)."""
    import pydeck as pdk

    gj = _geojson()
    if not gj or not eur_m2_barrio:
        return None
    vals = sorted(eur_m2_barrio.values())
    lo, hi = vals[int(.05 * len(vals))], vals[int(.95 * len(vals)) - 1]
    feats = []
    for f in gj["features"]:
        b = f["properties"]["barrio"]
        v = eur_m2_barrio.get(b)
        color = _color_escala((v - lo) / (hi - lo)) + [215] if v else [220, 214, 205, 120]
        feats.append({**f, "properties": {**f["properties"], "color": color,
                                          "valor": f"{num(v)} €/m²" if v else "sin datos"}})
    capa = pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats},
                     get_fill_color="properties.color", get_line_color=[255, 255, 255, 220],
                     line_width_min_pixels=1, pickable=True, auto_highlight=True,
                     highlight_color=[27, 36, 64, 90])
    return pdk.Deck(layers=[capa], map_style=CARTO_LIGHT, map_provider="carto",
                    initial_view_state=pdk.ViewState(latitude=40.425, longitude=-3.69, zoom=10.4),
                    tooltip={"html": "<b>{barrio}</b><br/>{distrito}<br/><b>{valor}</b>",
                             "style": _TOOLTIP})


_TOOLTIP = {"backgroundColor": NAVY, "color": "#fff", "fontSize": "12px", "borderRadius": "10px",
            "padding": "8px 10px", "fontFamily": "Plus Jakarta Sans, sans-serif"}


def _zoom(lats: list[float], lons: list[float]) -> float:
    span = max(max(lats) - min(lats), (max(lons) - min(lons)) * .76, 1e-4)
    return max(10.5, min(14.2, math.log2(0.36 / span) + 8.5))


def mapa_pisos(pisos: list[Listing], seleccionado: Optional[Listing] = None,
               zonas: Iterable[str] = (), zoom: Optional[float] = None):
    """Pisos numerados sobre el plano de barrios; el seleccionado en coral y centrado."""
    import pandas as pd
    import pydeck as pdk

    sel = seleccionado.external_id if seleccionado else None
    zonas = set(zonas)
    df = pd.DataFrame([{"n": str(i), "lat": l.lat, "lon": l.lon, "titulo": l.titulo,
                        "precio": eur(l.precio), "m2": l.superficie_m2, "hab": l.habitaciones,
                        "color": [226, 88, 62, 255] if l.external_id == sel else [27, 36, 64, 235],
                        "r": 15 if l.external_id == sel else 11, "z": 1 if l.external_id == sel else 0}
                       for i, l in enumerate(pisos, start=1)]).sort_values("z")
    capas = []
    gj = _geojson()
    if gj:
        feats = [{**f, "properties": {**f["properties"], "fill": [226, 88, 62, 34]
                                      if (f["properties"]["barrio"] in zonas or f["properties"]["distrito"] in zonas)
                                      else [255, 255, 255, 0]}} for f in gj["features"]]
        capas.append(pdk.Layer("GeoJsonLayer", {"type": "FeatureCollection", "features": feats},
                               get_fill_color="properties.fill", get_line_color=[27, 36, 64, 70],
                               line_width_min_pixels=1, pickable=False))
    capas.append(pdk.Layer("ScatterplotLayer", df, get_position="[lon, lat]", get_fill_color="color",
                           get_radius="r", radius_units="'pixels'", pickable=True, stroked=True,
                           get_line_color=[255, 255, 255], line_width_min_pixels=2))
    capas.append(pdk.Layer("TextLayer", df, get_position="[lon, lat]", get_text="n", get_size=11,
                           get_color=[255, 255, 255], font_weight=700,
                           font_family="'Plus Jakarta Sans, sans-serif'",
                           get_text_anchor="'middle'", get_alignment_baseline="'center'"))
    if seleccionado is not None:
        lat, lon, z = seleccionado.lat, seleccionado.lon, zoom or 15
    else:
        lat, lon = df["lat"].mean(), df["lon"].mean()
        z = zoom or _zoom(df["lat"].tolist(), df["lon"].tolist())
    return pdk.Deck(layers=capas, map_style=CARTO_LIGHT, map_provider="carto",
                    initial_view_state=pdk.ViewState(latitude=lat, longitude=lon, zoom=z),
                    tooltip={"html": "<b>{n}. {titulo}</b><br/>{precio} · {m2} m² · {hab} hab.",
                             "style": _TOOLTIP})
