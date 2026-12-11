"""vecindArI · interfaz (Streamlit).  Ejecutar:  streamlit run app.py

Simula un portal inmobiliario con un asistente conversacional, sobre los anuncios reales
de idealista18 (venta, Madrid capital, 2018). Las piezas visuales (fachadas, tarjetas,
mapas) están en `src/pisochat/ui.py` y los estilos en `assets/estilo.css`.
"""
from __future__ import annotations

import html
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

import streamlit as st

from pisochat import ui
from pisochat.dialogue import _TEXTO_ORDEN, ChatSession, Turn, describe, eur, num
from pisochat.extractor import build_extractor
from pisochat.geo import BARRIOS, DISTRITOS
from pisochat.ingest import ingest
from pisochat.modelo import cargar_modelo
from pisochat.repository import SQLiteRepository
from pisochat.schema import FilterUpdate, Listing, SearchFilters
from pisochat.sources import IdealistaSource

APP = "vecindArI"
RAIZ = Path(__file__).parent
DB_PATH = os.getenv("PISOCHAT_DB", str(RAIZ / "data" / "pisos.db"))
PAGE = 10
ORDENES = {"mejor_precio": "Mejor precio para lo que es", "precio_asc": "Más baratos",
           "precio_desc": "Más caros", "superficie_desc": "Más grandes",
           "precio_m2_asc": "Menor precio por m²", "metro_cerca": "Más cerca del metro",
           "recientes": "Más recientes"}
# (icono, clase de color, categoría, consulta)
EJEMPLOS = [
    ("buscar", "c1", "Buscar", "2 habitaciones en Chamberí, cerca del metro, hasta 400.000 €"),
    ("etiqueta", "c2", "Chollos", "Un chollo con terraza en el barrio de Salamanca"),
    ("chispa", "c3", "Valorar", "¿Cuánto debería costar un piso de 80 m² en Tetuán con ascensor?"),
    ("grafica", "c4", "Zonas", "¿Cuánto cuesta el metro cuadrado en Retiro?"),
]
# Atajos para afinar una búsqueda ya hecha: se envían al asistente como si los escribiera el usuario
AFINAR = ["Con terraza", "Con ascensor", "Que no sea un bajo", "Solo chollos", "Más baratos primero"]

st.set_page_config(page_title=f"{APP} · pisos en Madrid", page_icon="🏘️", layout="wide")
st.markdown(f"<style>{(RAIZ / 'assets' / 'estilo.css').read_text(encoding='utf-8')}</style>",
            unsafe_allow_html=True)


# ------------------------------------------------------------------------- estado
@st.cache_resource
def get_repo() -> SQLiteRepository:
    repo = SQLiteRepository(DB_PATH)
    if repo.total() == 0:  # primera ejecución: carga los anuncios
        ingest(repo, IdealistaSource())
    return repo


@st.cache_resource
def get_extractor():
    return build_extractor()


def get_session() -> ChatSession:
    if "session" not in st.session_state:
        st.session_state.session = ChatSession(get_repo(), get_extractor(), page_size=PAGE,
                                               modelo=cargar_modelo())
        st.session_state.messages = [(
            "assistant",
            f"¡Hola! Soy **{APP}**. Cuéntame qué piso buscas en Madrid y te enseño los que encajan. "
            "También puedo decirte si un piso está bien de precio o cuánto cuesta una zona.")]
        st.session_state.pisos = []
        st.session_state.total = 0
        st.session_state.buscado = False
    return st.session_state.session


def show_turn(turn: Turn) -> None:
    st.session_state.messages.append(("assistant", turn.texto))
    if turn.buscado:
        st.session_state.pisos = list(turn.items)
        st.session_state.total = turn.total
        st.session_state.buscado = True


def pedir(texto: str) -> None:
    """Callback de botones: deja un mensaje pendiente para el asistente."""
    st.session_state.pendiente = texto


def afinar() -> None:
    elegido = st.session_state.get("afinar")
    if elegido:
        st.session_state.pendiente = elegido
    st.session_state.afinar = None


def cambiar_orden() -> None:
    orden = st.session_state.orden_sel
    show_turn(st.session_state.session.apply_manual(FilterUpdate(orden=orden)))


def nueva_busqueda() -> None:
    for k in ("session", "messages", "pisos", "total", "buscado"):
        st.session_state.pop(k, None)


# ------------------------------------------------------------------------- datos de portada
@st.cache_data(show_spinner=False)
def precios_barrio(_repo: SQLiteRepository) -> dict[str, float]:
    return {r["barrio"]: r["eur_m2_medio"] for r in _repo.conn.execute(
        "SELECT barrio, eur_m2_medio FROM v_resumen_barrio")}


@st.cache_data(show_spinner=False)
def precios_distrito(_repo: SQLiteRepository) -> list[dict]:
    return [dict(r) for r in _repo.conn.execute(
        "SELECT distrito, ROUND(AVG(precio_m2)) AS eur_m2, COUNT(*) AS anuncios "
        "FROM listings GROUP BY distrito ORDER BY eur_m2 DESC")]


@st.cache_data(show_spinner=False)
def demo_portada(_repo: SQLiteRepository) -> tuple[int, Listing | None]:
    """Conversación de ejemplo de la portada, con datos reales (no inventados)."""
    f = SearchFilters(distritos=["Chamberí"], habitaciones_min=2, habitaciones_max=2,
                      precio_max=400_000, dist_metro_max_km=0.5)
    r = _repo.search(f, limit=1)
    return r.total, (r.items[0] if r.items else None)


@st.cache_data(show_spinner=False)
def resumen_zona(_repo: SQLiteRepository, distritos: tuple, barrios: tuple):
    return _repo.resumen_zona(SearchFilters(distritos=list(distritos), barrios=list(barrios)))


# ------------------------------------------------------------------------- mapa en diálogo
@st.dialog("Ubicación del piso", width="large")
def ver_en_mapa(n: int, l: Listing) -> None:
    st.markdown(f"**{n}. {html.escape(l.titulo)}** · {eur(l.precio)} · {l.superficie_m2} m²")
    st.caption(f"Metro a {ui.dist_txt(l.dist_metro_km)} · {ui.dist_txt(l.dist_centro_km)} de Sol · "
               "en coral este piso; en azul, el resto de la lista")
    st.pydeck_chart(ui.mapa_pisos(st.session_state.pisos, seleccionado=l), height=480)
    st.link_button("Abrir en Google Maps", icon=":material/open_in_new:",
                   url=f"https://www.google.com/maps/search/?api=1&query={l.lat},{l.lon}")


def card(n: int, l: Listing) -> None:
    with st.container(border=True, key=f"card_{l.external_id}"):
        c_img, c_body = st.columns([0.78, 1.5], vertical_alignment="center")
        c_img.markdown(ui.card_imagen_html(n, l), unsafe_allow_html=True)
        with c_body:
            st.markdown(ui.card_cuerpo_html(l), unsafe_allow_html=True)
            b1, b2 = st.columns([1, 1.15])
            if b1.button("Ver mapa", key=f"mapa_{l.external_id}", icon=":material/map:",
                         width="stretch"):
                ver_en_mapa(n, l)
            b2.button("¿Buen precio?", key=f"precio_{l.external_id}", width="stretch",
                      icon=":material/chat_bubble:", type="primary", on_click=pedir,
                      args=(f"¿Está bien de precio el piso {n}?",))


# ------------------------------------------------------------------------- arranque
try:
    with st.spinner("Preparando los anuncios (solo la primera vez, unos segundos)…"):
        session = get_session()
except FileNotFoundError as e:
    st.error(f"{e}")
    st.stop()
repo = get_repo()
modo = get_extractor().name
modelo_precio = cargar_modelo()
error_modelo = modelo_precio.metricas.get("mdape_pct", 8) if modelo_precio else 8

# ------------------------------------------------------------------------- barra lateral: asistente
with st.sidebar:
    st.markdown(ui.logo_html("Tu asistente para encontrar piso en Madrid", grande=True),
                unsafe_allow_html=True)
    es_claude = modo == "claude"
    if es_claude:  # sin clave no se muestra nada: la app funciona igual con el motor de reglas
        st.markdown('<span class="va-status"><i></i>Conectado a Claude</span>', unsafe_allow_html=True)

    historial = st.container(height=430, border=False, key="historial")
    prompt = st.chat_input("Escribe qué buscas…")
    prompt = prompt or st.session_state.pop("pendiente", None)
    if prompt:
        st.session_state.messages.append(("user", prompt))
        with st.spinner("Pensando…"):
            show_turn(session.send(prompt))
    with historial:
        for role, text in st.session_state.messages:
            with st.chat_message(role, avatar=":material/person:" if role == "user"
                                 else ":material/home_work:"):
                # marcador invisible para dar estilo distinto a cada lado de la conversación
                st.markdown(f'<span class="va-{"u" if role == "user" else "a"}"></span>' +
                            (html.escape(text) if role == "user" else text),
                            unsafe_allow_html=True)

    if st.session_state.pisos:
        st.markdown('<div class="va-side-label">Afinar la búsqueda</div>', unsafe_allow_html=True)
        st.pills("Afinar la búsqueda", AFINAR, key="afinar", on_change=afinar,
                 label_visibility="collapsed")

    st.button("Nueva búsqueda", icon=":material/refresh:", width="stretch", on_click=nueva_busqueda)

    with st.expander("Ajustar filtros a mano", icon=":material/tune:"):
        with st.form("manual", border=False):
            dist = st.multiselect("Distritos", DISTRITOS,
                                  default=[d for d in session.filters.distritos if d in DISTRITOS])
            barr = st.multiselect("Barrios", BARRIOS,
                                  default=[b for b in session.filters.barrios if b in BARRIOS])
            c1, c2 = st.columns(2)
            pmax = c1.number_input("Precio máximo (€)", 0, 10_000_000,
                                   session.filters.precio_max or 0, 10_000)
            hab = c2.number_input("Habitaciones (mín.)", 0, 10, session.filters.habitaciones_min or 0)
            anom = st.checkbox("Mostrar precios anómalos", value=session.filters.incluir_anomalos)
            ok = st.form_submit_button("Buscar", width="stretch", type="primary")
        if ok:
            limpiar = [g for g, vacio in (("precio", not pmax), ("habitaciones", not hab),
                                          ("ubicacion", not (dist or barr))) if vacio]
            show_turn(session.apply_manual(FilterUpdate(
                distritos=dist, barrios=barr, precio_max=pmax or None,
                habitaciones_min=hab or None, incluir_anomalos=anom, limpiar=limpiar)))
            st.rerun()

    with st.expander("Sobre los datos y los modelos", icon=":material/info:"):
        filas = [("base_datos", f"<b>{num(repo.total())} pisos</b> en venta en Madrid capital: anuncios "
                                "reales de 2018 (dataset idealista18, licencia ODbL). Sin fotos ni texto.")]
        filas.append(("cerebro", "Comprensión del lenguaje: <b>" + (
            "Claude (modelo de lenguaje)" if es_claude else "motor de reglas propio") + "</b>."))
        if modelo_precio:
            filas.append(("chispa", f"Valor estimado: modelo <b>LightGBM</b> ({html.escape(modelo_precio.version)}), "
                                    f"error mediano ±{error_modelo:.0f} % en validación cruzada."))
        trazador = getattr(get_extractor(), "trazador", None)
        if trazador is not None and trazador.trazas:
            r = trazador.resumen()
            filas.append(("grafica", f"<b>LLMOps</b> · {r['llamadas']} llamadas, {r['errores']} errores · "
                                     f"latencia media {(r['latencia_media_ms'] or 0) / 1000:.2f} s · tokens "
                                     f"{num(r['tokens_entrada'])} / {num(r['tokens_salida'])}"
                                     + (f" · coste {r['coste_total_usd']:.4f} $"
                                        if r["coste_total_usd"] is not None else "")))
        st.markdown('<div class="va-about">' + "".join(
            f"<div>{ui.icono(i, 15)}<span>{t}</span></div>" for i, t in filas) + "</div>",
            unsafe_allow_html=True)

# ------------------------------------------------------------------------- cabecera
st.markdown(f"""
<div class="va-top">
  <div class="va-crumbs">{ui.icono("pin", 15)}<b>Madrid capital</b> · Pisos en venta</div>
  <div class="va-top-pills">
    <span class="va-pill">{ui.icono("base_datos", 14)}{num(repo.total())} anuncios reales</span>
    <span class="va-pill">{ui.icono("pin", 14)}21 distritos · 134 barrios</span>
    <span class="va-pill">{ui.icono("chispa", 14)}Valor estimado ±{error_modelo:.0f} %</span>
  </div>
</div>""", unsafe_allow_html=True)

pisos: list[Listing] = st.session_state.pisos


# ------------------------------------------------------------------------- portada
def portada() -> None:
    n_demo, piso_demo = demo_portada(repo)
    mini = ""
    if piso_demo is not None:
        b = ui.badges(piso_demo)
        chip = f'<span class="va-badge va-b-{b[0][1]}">{html.escape(b[0][0])}</span>' if b else ""
        mini = f"""<div class="va-mini"><div class="va-mini-img">{ui.fachada_svg(piso_demo)}</div>
          <div><b>{eur(piso_demo.precio)}</b><small>{html.escape(piso_demo.titulo)} · {piso_demo.superficie_m2} m²</small>
          <div>{chip}</div></div></div>"""
    st.markdown(f"""
<div class="va-hero">
  <div style="position:relative;z-index:1">
    <span class="va-eyebrow">{ui.icono("chispa", 14)} Asistente inmobiliario con IA</span>
    <h1>Cuéntanos cómo es tu casa.<br><em>Nosotros la encontramos.</em></h1>
    <p class="va-lead">Escribe en el asistente como se lo dirías a una persona: zona, presupuesto,
      habitaciones, «cerca del metro», «que no sea un bajo»… Te enseñamos los pisos que encajan y
      te decimos si su precio es razonable.</p>
    <div class="va-stats">
      <div><b>{num(repo.total())}</b><small>pisos en venta</small></div>
      <div><b>134</b><small>barrios de Madrid</small></div>
      <div><b>±{error_modelo:.0f} %</b><small>error del valor estimado</small></div>
    </div>
  </div>
  <div class="va-demo">
    <div class="va-demo-h"><i></i>Así funciona · ejemplo con datos reales</div>
    <div class="va-bub u">2 habitaciones en Chamberí, cerca del metro, hasta 400.000 €</div>
    <div class="va-bub a">He encontrado <b>{num(n_demo)} pisos</b>. Te enseño primero los que mejor
      están de precio para lo que son:</div>
    {mini}
  </div>
  {ui.skyline_svg()}
</div>""", unsafe_allow_html=True)

    st.markdown('<div class="va-h2">Prueba con…</div><div class="va-h2-sub">Pulsa un ejemplo y el '
                'asistente lo resolverá en la barra de la izquierda.</div>', unsafe_allow_html=True)
    cols = st.columns(4)
    for i, (ico, cls, cat, txt) in enumerate(EJEMPLOS):
        with cols[i]:
            with st.container(key=f"tile_{i}"):
                st.markdown(f'<div class="va-tile-ico {cls}">{ui.icono(ico, 20)}</div>'
                            f'<span class="va-tile-go">→</span><div class="va-tile-k">{cat}</div>'
                            f'<div class="va-tile-q">{html.escape(txt)}</div>', unsafe_allow_html=True)
                st.button(txt, key=f"ej_{i}", on_click=pedir, args=(txt,))

    st.markdown('<div class="va-h2">¿Cuánto cuesta vivir en cada barrio?</div><div class="va-h2-sub">'
                'Precio medio del metro cuadrado en los anuncios de 2018. Pasa el ratón por el mapa.</div>',
                unsafe_allow_html=True)
    with st.container(key="panel_precios"):
        c_map, c_rank = st.columns([1.6, 1], gap="large")
        deck = ui.mapa_precios(precios_barrio(repo))
        with c_map:
            if deck is not None:
                st.pydeck_chart(deck, height=430)
            vals = sorted(precios_barrio(repo).values())
            st.markdown(f'<div class="va-legend"><span>{num(vals[int(.05 * len(vals))])} €/m²</span>'
                        f'<span class="bar" style="background:{ui.escala_css()}"></span>'
                        f'<span>{num(vals[int(.95 * len(vals)) - 1])} €/m²</span></div>',
                        unsafe_allow_html=True)
        with c_rank:
            dist = precios_distrito(repo)
            st.markdown(ui.ranking_html(dist[:5], "Distritos más caros", "caro")
                        + ui.ranking_html(dist[-5:][::-1], "Distritos más asequibles", "barato"),
                        unsafe_allow_html=True)

    st.markdown(f"""
<div class="va-h2">Cómo funciona</div><div class="va-h2-sub">La IA entiende lo que pides; los datos y
el modelo ponen los números. Nada se inventa.</div>
<div class="va-steps">
  <div class="va-step"><div class="va-step-n">01</div><h5>Escribe como hablas</h5>
    <p>«Algo luminoso cerca del metro y que no sea un bajo». Claude interpreta la petición y la
    convierte en filtros medibles.</p></div>
  <div class="va-step"><div class="va-step-n">02</div><h5>Búsqueda sobre anuncios reales</h5>
    <p>Los filtros se ejecutan con SQL sobre {num(repo.total())} anuncios. El asistente nunca escribe SQL
    ni se inventa pisos o precios.</p></div>
  <div class="va-step"><div class="va-step-n">03</div><h5>Valor estimado con ML</h5>
    <p>Un modelo LightGBM estima lo que debería costar cada piso (±{error_modelo:.0f} %), para detectar
    chollos y precios inflados.</p></div>
</div>
<div class="va-foot">Datos: idealista18 (ODbL 1.0) · Anuncios de 2018 · Prototipo de TFM</div>
""", unsafe_allow_html=True)


if not pisos:
    if st.session_state.get("buscado"):
        st.markdown(f"""<div class="va-empty">{ui.icono("buscar", 34, 1.6)}
<h3>No hay pisos con esos filtros</h3>
<p>{html.escape(describe(session.filters)[:1].upper() + describe(session.filters)[1:])}.<br>Prueba a quitar algún requisito en el
asistente («quita el límite de precio», «también en Tetuán»…).</p></div>""", unsafe_allow_html=True)
    portada()
    st.stop()

# ------------------------------------------------------------------------- resultados
total = st.session_state.total
f = session.filters
lugares = [*f.distritos, *f.barrios]
cab1, cab2 = st.columns([2.6, 1], vertical_alignment="bottom")
with cab1:
    donde = " / ".join(lugares) if lugares else "todo Madrid"
    st.markdown(f'<div class="va-res-h">{num(total)} pisos en venta <em>en {html.escape(donde)}</em></div>',
                unsafe_allow_html=True)
    chips = [c for c in describe(f).split(", ") if c not in _TEXTO_ORDEN.values()
             and not c.startswith("en ")]
    if chips:
        st.markdown('<div class="va-chips">' + "".join(
            f'<span class="va-chip">{ui.icono("filtro", 12, 2.2)}{html.escape(c)}</span>' for c in chips)
            + "</div>", unsafe_allow_html=True)
with cab2:
    with st.container(key="orden_box"):
        st.selectbox("Ordenar por", list(ORDENES), format_func=ORDENES.get, key="orden_sel",
                     index=list(ORDENES).index(f.orden), on_change=cambiar_orden)

if lugares:
    rz = resumen_zona(repo, tuple(f.distritos), tuple(f.barrios))
    if rz is not None:
        st.markdown(f"""
<div class="va-zona">
  <div class="va-zona-t">{ui.icono("grafica", 22)}<div><small>Mercado de la zona</small>
    <b>{html.escape(" / ".join(lugares))}</b></div></div>
  <div><small>€/m² mediano</small><b>{num(rz.mediana_eur_m2)} €</b></div>
  <div><small>Rango €/m²</small><b>{num(rz.p10_eur_m2)} – {num(rz.p90_eur_m2)}</b></div>
  <div><small>Precio mediano</small><b>{eur(rz.mediana_precio)}</b></div>
  <div><small>Anuncios</small><b>{num(rz.anuncios)}</b></div>
</div>""", unsafe_allow_html=True)
else:
    st.write("")

col_lista, col_mapa = st.columns([1.7, 1], gap="medium")
with col_lista:
    for i, l in enumerate(pisos, start=1):
        card(i, l)
    if len(pisos) < total and st.button(f"Ver más pisos · {len(pisos)} de {num(total)}",
                                        width="stretch", type="primary", key="ver_mas",
                                        icon=":material/expand_more:"):
        st.session_state.pisos += session.more()
        st.rerun()
with col_mapa:
    with st.container(key="mapa_sticky"):
        st.pydeck_chart(ui.mapa_pisos(pisos, zonas=lugares), height=640)
        st.markdown('<div class="va-map-cap"><i></i>Pisos de la lista'
                    + ('&nbsp;&nbsp;<i class="z"></i>Zona buscada' if lugares else "") + "</div>",
                    unsafe_allow_html=True)
