from types import SimpleNamespace

import pytest

from pisochat import vago
from pisochat.dialogue import ChatSession, describe
from pisochat.extractor import ClaudeExtractor, ResilientExtractor, RuleBasedExtractor, _prompt
from pisochat.geo import ZONAS, canonicalize, find_places
from pisochat.llmops import Trazador, coste_usd
from pisochat.modelo import cargar_modelo
from pisochat.repository import SQLiteRepository
from pisochat.schema import FilterUpdate, SearchFilters, apply_update
from pisochat.sources import IdealistaSource


@pytest.fixture(scope="module")
def repo():
    r = SQLiteRepository(":memory:")
    r.replace_source("idealista18", IdealistaSource().fetch())
    return r


def ex(msg, current=None):
    return RuleBasedExtractor().extract(msg, current or SearchFilters()).update


# ---- geo ---------------------------------------------------------------------------
def test_barrios_por_nombre_popular():
    dis, bar, fuera = find_places("piso en Malasaña o Chueca")
    assert bar == ["Malasaña-Universidad", "Chueca-Justicia"] and not dis and not fuera


def test_zona_y_almendra():
    assert find_places("algo en la zona norte")[0] == ZONAS["norte"]
    assert find_places("dentro de la M-30")[0] == ZONAS["almendra central"]


def test_barrio_ambiguo_necesita_preposicion():
    assert find_places("dame la lista de pisos")[1] == []
    assert find_places("en Lista")[1] == ["Lista"]
    assert find_places("que le dé el sol")[1] == []


def test_la_latina_popular_no_es_el_distrito():
    dis, bar, _ = find_places("en La Latina")
    assert dis == [] and bar == ["Palacio", "Lavapiés-Embajadores"]


def test_fuera_de_madrid():
    assert find_places("pisos en Getafe")[2] == ["Getafe"]


def test_canonicalize():
    (dis, bar), unk = canonicalize(["chamberi", "Malasaña"], ["salamanca"], ["sur"])
    assert "Chamberí" in dis and "Salamanca" in dis and "Usera" in dis
    assert bar == ["Malasaña-Universidad"] and unk == []
    assert canonicalize(["Getafe"], [], [])[1] == ["Getafe"]


# ---- extractor por reglas ----------------------------------------------------------
def test_reglas_basico():
    u = ex("piso en Malasaña hasta 400.000 euros con 2 habitaciones y ascensor")
    assert u.barrios == ["Malasaña-Universidad"] and u.precio_max == 400_000
    assert u.habitaciones_min == u.habitaciones_max == 2 and u.ascensor is True


@pytest.mark.parametrize("texto,precio", [
    ("máximo 1,2 millones", 1_200_000), ("hasta 350 mil euros", 350_000),
    ("como mucho 300k", 300_000), ("en Retiro por 150.000", 150_000)])
def test_formatos_de_precio(texto, precio):
    assert ex(texto).precio_max == precio


def test_rango_y_minimo_de_habitaciones():
    u = ex("entre 200.000 y 300.000 € con al menos 3 dormitorios y 90 m2")
    assert (u.precio_min, u.precio_max) == (200_000, 300_000)
    assert u.habitaciones_min == 3 and u.habitaciones_max is None and u.superficie_min == 90


def test_lenguaje_vago():
    u = ex("algo luminoso cerca del metro en Chamberí, que no sea un bajo, edificio moderno")
    assert u.dist_metro_max_km == vago.CERCA_METRO_KM and u.exterior is True
    assert u.planta_min == 1 and u.anio_min == vago.MODERNO_ANIO
    assert ex("un chollo céntrico").precio_rel_max == vago.CHOLLO
    assert ex("un chollo céntrico").dist_centro_max_km == vago.CENTRICO_KM
    assert ex("barato para la zona").precio_rel_max == vago.BARATO_ZONA
    assert ex("obra nueva").estados == ["obra nueva"]


def test_distancia_al_metro_no_es_superficie():
    u = ex("a menos de 300 metros del metro, al menos 80 m2")
    assert u.dist_metro_max_km == 0.3 and u.superficie_min == 80


def test_ano_no_es_precio():
    u = ex("construido después de 1990, hasta 300k")
    assert u.anio_min == 1990 and u.precio_max == 300_000 and u.precio_min is None


def test_no_soportado_y_alquiler_avisan():
    res = RuleBasedExtractor().extract("alquiler tranquilo en Chamberí", SearchFilters())
    assert res.update.pide_alquiler and res.update.no_soportado == ["tranquilo"]
    assert any("venta" in a for a in res.avisos) and any("tranquilo" in a for a in res.avisos)


@pytest.mark.parametrize("texto,orden", [
    ("ponme el más caro primero", "precio_desc"), ("primero los más caros", "precio_desc"),
    ("ordénalos del más caro al más barato", "precio_desc"),
    ("ordena por precio de mayor a menor", "precio_desc"), ("quiero ver el más caro arriba", "precio_desc"),
    ("el más barato primero", "precio_asc"), ("de más barato a más caro", "precio_asc"),
    ("los más grandes primero", "superficie_desc"), ("ordena por tamaño", "superficie_desc"),
])
def test_ordenacion(texto, orden):
    assert ex(texto).orden == orden


@pytest.mark.parametrize("texto", ["¿qué tiempo hace mañana?", "cuéntame un chiste"])
def test_fuera_de_tema(repo, texto):
    t = ChatSession(repo, RuleBasedExtractor()).send(texto)
    assert not t.buscado and t.texto.startswith("Solo puedo ayudarte con pisos")


def test_claude_fuera_de_tema():
    client = FakeClient({"fuera_de_tema": True})
    res = ClaudeExtractor(client=client, trazador=Trazador(path=None)).extract("hola", SearchFilters())
    assert res.update.is_empty() and res.pregunta.startswith("Solo puedo ayudarte con pisos")


def test_relativo_mas_barato():
    assert ex("algo más barato", SearchFilters(precio_max=400_000)).precio_max == 340_000


def test_ubicacion_reemplaza_o_anade():
    cur = SearchFilters(distritos=["Retiro"])
    assert apply_update(cur, ex("mejor en Chamberí", cur)).distritos == ["Chamberí"]
    assert apply_update(cur, ex("también en Chamberí", cur)).distritos == ["Retiro", "Chamberí"]


def test_limpiar_y_reset():
    cur = SearchFilters(precio_max=300_000, terraza=True, dist_metro_max_km=0.5)
    new = apply_update(cur, ex("quita el límite de precio", cur))
    assert new.precio_max is None and new.terraza is True
    assert apply_update(cur, ex("sin filtro de metro", cur)).dist_metro_max_km is None
    assert apply_update(cur, ex("empezar de nuevo", cur)) == SearchFilters()


def test_rango_invertido_se_corrige():
    new = apply_update(SearchFilters(), FilterUpdate(precio_min=300_000, precio_max=200_000))
    assert (new.precio_min, new.precio_max) == (200_000, 300_000)


# ---- repositorio -------------------------------------------------------------------
def test_busqueda_respeta_todos_los_filtros(repo):
    f = SearchFilters(distritos=["Chamberí"], precio_max=500_000, habitaciones_min=2,
                      dist_metro_max_km=0.5, planta_min=1, ascensor=True,
                      estados=["buen estado", "obra nueva"], orden="precio_asc")
    res = repo.search(f, limit=1000)
    assert res.total == len(res.items) > 0
    for l in res.items:
        assert l.distrito == "Chamberí" and l.precio <= 500_000 and l.habitaciones >= 2
        assert l.dist_metro_km <= 0.5 and l.planta >= 1 and l.ascensor
        assert l.estado in ("buen estado", "obra nueva")
    assert [l.precio for l in res.items] == sorted(l.precio for l in res.items)


def test_precio_relativo_usa_el_modelo(repo):
    res = repo.search(SearchFilters(precio_rel_max=0.85), limit=200)
    assert res.total > 0
    for l in res.items:
        rel = l.precio_rel_modelo if l.precio_rel_modelo is not None else l.precio_rel_barrio
        assert rel <= 0.85


def test_resumen_zona(repo):
    r = repo.resumen_zona(SearchFilters(distritos=["Salamanca"]))
    m = repo.resumen_zona(SearchFilters(distritos=["Villaverde"]))
    assert r.anuncios > 1000 and r.mediana_eur_m2 > m.mediana_eur_m2
    assert r.p10_eur_m2 <= r.mediana_eur_m2 <= r.p90_eur_m2
    assert {b["distrito"] for b in r.barrios} == {"Salamanca"}


def test_ubicacion_es_or(repo):
    a = repo.count(SearchFilters(distritos=["Retiro"]))
    b = repo.count(SearchFilters(barrios=["Goya"]))
    assert repo.count(SearchFilters(distritos=["Retiro"], barrios=["Goya"])) == a + b


def test_base_de_version_anterior_se_regenera(tmp_path):
    import sqlite3
    db = tmp_path / "vieja.db"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE listings (source TEXT, external_id TEXT, precio INTEGER)")
    con.execute("INSERT INTO listings VALUES ('x', '1', 100)")
    con.commit()
    con.close()
    r = SQLiteRepository(db)
    assert r.total() == 0  # tabla recreada con el esquema actual: la app la vuelve a cargar
    assert r.count(SearchFilters(precio_rel_max=0.85)) == 0


def test_anomalos_ocultos_por_defecto_y_orden_mejor_precio(repo):
    f = SearchFilters(distritos=["Centro"])
    con = f.model_copy(update={"incluir_anomalos": True})
    assert repo.count(con) > repo.count(f)
    assert all(l.precio_rel_modelo >= 0.6 for l in repo.search(f, limit=500).items)
    rel = [l.precio_rel_modelo for l in repo.search(f, limit=20).items]
    assert rel == sorted(rel)  # por defecto: más por debajo de su precio estimado primero


def test_mas_caro_primero(repo):
    f = SearchFilters(distritos=["Retiro"], orden="precio_desc")
    p = [l.precio for l in repo.search(f, limit=10).items]
    assert p == sorted(p, reverse=True)


def test_sql_injection_no_afecta(repo):
    assert repo.count(SearchFilters(barrios=["x'; DROP TABLE listings; --"])) == 0
    assert repo.total() > 0


def test_paginacion_y_orden_metro(repo):
    f = SearchFilters(distritos=["Tetuán"], orden="metro_cerca")
    p1, p2 = repo.search(f, 5, 0).items, repo.search(f, 5, 5).items
    assert not {l.external_id for l in p1} & {l.external_id for l in p2}
    d = [l.dist_metro_km for l in p1 + p2]
    assert d == sorted(d)


# ---- diálogo -----------------------------------------------------------------------
def test_conversacion_completa(repo):
    s = ChatSession(repo, RuleBasedExtractor())
    t = s.send("piso en Chamberí hasta 400.000 euros con 2 habitaciones")
    assert t.buscado and t.total > 0 and "Chamberí" in t.texto
    t2 = s.send("que esté cerca del metro")
    assert s.filters.dist_metro_max_km == 0.5 and s.filters.precio_max == 400_000
    assert t2.total <= t.total


def test_sin_resultados_sugiere(repo):
    t = ChatSession(repo, RuleBasedExtractor()).send(
        "en Salamanca hasta 50.000 euros con piscina")
    assert t.total == 0 and "Prueba a quitar" in t.texto


def test_fuera_de_madrid_no_busca(repo):
    t = ChatSession(repo, RuleBasedExtractor()).send("piso en Getafe")
    assert not t.buscado and "Madrid capital" in t.texto


def test_mensaje_sin_criterios_pregunta(repo):
    t = ChatSession(repo, RuleBasedExtractor()).send("hola")
    assert not t.buscado and "Por ejemplo" in t.texto


def test_describe():
    f = SearchFilters(barrios=["Goya"], precio_max=300_000, dist_metro_max_km=0.25, ascensor=False)
    assert describe(f) == "en Goya, hasta 300.000 €, metro a ≤250 m, sin ascensor"


# ---- Claude (cliente simulado) -----------------------------------------------------
class FakeClient:
    def __init__(self, payload, tool="actualizar_busqueda"):
        self.payload, self.tool, self.calls = payload, tool, []
        self.messages = SimpleNamespace(create=self._create)

    def _create(self, **kw):
        self.calls.append(kw)
        block = SimpleNamespace(type="tool_use", name=self.tool, input=self.payload)
        usage = SimpleNamespace(input_tokens=4000, output_tokens=100)
        return SimpleNamespace(content=[block], usage=usage)


def test_claude_extractor_usa_tool_calling_y_valida_lugares():
    client = FakeClient({"barrios": ["malasaña", "Getafe"], "zonas": ["norte"],
                         "precio_max": 300000, "dist_metro_max_km": 0.5})
    res = ClaudeExtractor(client=client, trazador=Trazador(path=None)).extract(
        "algo en Malasaña o Getafe", SearchFilters())
    assert res.update.barrios == ["Malasaña-Universidad"] and res.update.zonas == []
    assert res.update.distritos == ZONAS["norte"]
    assert any("Getafe" in a for a in res.avisos)
    call = client.calls[0]
    assert call["tool_choice"] == {"type": "any"}
    assert [t["name"] for t in call["tools"]] == [
        "actualizar_busqueda", "estimar_precio", "estadisticas_zona"]
    assert "dist_metro_max_km" in call["tools"][0]["input_schema"]["properties"]


def test_claude_puede_elegir_estimar_precio_y_queda_trazado():
    tr = Trazador(path=None)
    client = FakeClient({"barrio": "Malasaña", "superficie_m2": 70}, tool="estimar_precio")
    res = ClaudeExtractor(client=client, model="claude-haiku-5-5", trazador=tr).extract(
        "¿cuánto vale un piso de 70 m² en Malasaña?", SearchFilters())
    assert res.accion == "estimar_precio"
    assert res.consulta_precio.barrio == "Malasaña-Universidad"
    t = tr.trazas[0]
    assert t.ok and t.herramienta == "estimar_precio" and t.tokens_entrada == 4000
    assert t.coste_usd == pytest.approx(coste_usd("claude-haiku-5-5", 4000, 100))
    assert tr.resumen()["llamadas"] == 1


def test_traza_registra_errores():
    tr = Trazador(path=None)
    with pytest.raises(Exception):
        ClaudeExtractor(client=FakeClient({"precio_max": "mucho"}), trazador=tr).extract(
            "x", SearchFilters())
    assert not tr.trazas[0].ok and tr.resumen()["errores"] == 1


def test_prompt_incluye_las_reglas_vagas_y_los_filtros_actuales():
    p = _prompt(SearchFilters(precio_max=123_456), mostrados=7)
    assert "123456" in p and "dist_metro_max_km = 0.5" in p and "Malasaña-Universidad" in p
    assert "lista: 7" in p


def test_resiliente_cae_a_reglas_si_claude_falla():
    class Roto:
        name = "claude"

        def extract(self, *_):
            raise TimeoutError("sin red")

    r = ResilientExtractor(Roto())
    res = r.extract("en Retiro hasta 300.000 euros", SearchFilters())
    assert res.update.precio_max == 300_000 and r.last_error.startswith("TimeoutError")
    assert any("modo básico" in a for a in res.avisos)


def test_claude_salida_invalida_lanza():
    with pytest.raises(Exception):
        ClaudeExtractor(client=FakeClient({"precio_max": "mucho"}),
                        trazador=Trazador(path=None)).extract("x", SearchFilters())


# ---- enrutado a herramientas (reglas) ----------------------------------------------
@pytest.mark.parametrize("texto,accion", [
    ("¿cuánto debería costar un piso de 80 m2 en Tetuán?", "estimar_precio"),
    ("¿está caro el piso 3?", "estimar_precio"),
    ("¿el segundo es un chollo?", "estimar_precio"),
    ("¿cuánto cuesta el metro cuadrado en Chamberí?", "estadisticas_zona"),
    ("¿cómo está el mercado en Vallecas?", "estadisticas_zona"),
    ("piso de 3 habitaciones en Retiro hasta 400.000", "buscar"),
    ("un chollo en Tetuán", "buscar"),
])
def test_enrutado_por_reglas(texto, accion):
    assert RuleBasedExtractor().extract(texto, SearchFilters()).accion == accion


def test_precio_pedido_y_numero():
    c = RuleBasedExtractor().extract(
        "piden 300.000 por un piso de 70 m2 en Lavapiés, ¿está caro?", SearchFilters()).consulta_precio
    assert (c.barrio, c.superficie_m2, c.precio_pedido) == ("Lavapiés-Embajadores", 70, 300_000)


# ---- modelo de precio --------------------------------------------------------------
modelo = cargar_modelo()
requiere_modelo = pytest.mark.skipif(modelo is None, reason="modelo no entrenado")


@requiere_modelo
def test_modelo_estima_y_explica():
    e = modelo.estimar({"distrito": "Tetuán", "superficie_m2": 80, "ascensor": True})
    assert 100_000 < e.precio < 600_000 and len(e.contribuciones) == 4 and e.supuestos
    caro = modelo.estimar({"barrio": "Recoletos", "superficie_m2": 80, "ascensor": True})
    barato = modelo.estimar({"barrio": "San Cristóbal", "superficie_m2": 80, "ascensor": True})
    assert caro.precio > 2 * barato.precio
    grande = modelo.estimar({"barrio": "Goya", "superficie_m2": 150, "ascensor": True})
    assert grande.precio > modelo.estimar({"barrio": "Goya", "superficie_m2": 60, "ascensor": True}).precio


@requiere_modelo
def test_conversacion_con_herramientas(repo):
    s = ChatSession(repo, RuleBasedExtractor(), modelo=modelo)
    t = s.send("piden 300.000 por un piso de 70 m2 en Lavapiés, ¿está caro?")
    assert "El modelo estima" in t.texto and "Se piden 300.000 €" in t.texto and not t.buscado
    assert "necesito" in s.send("¿cuánto vale?").texto
    s.send("piso en Chamberí con ascensor")
    assert "el piso 2 (" in s.send("¿está caro el piso 2?").texto
    assert "No tengo un piso número 99" in s.send("¿está caro el piso 99?").texto
    assert "€/m²" in s.send("¿cuánto cuesta el metro cuadrado en Retiro?").texto


def test_sin_modelo_avisa(repo):
    t = ChatSession(repo, RuleBasedExtractor(), modelo=None).send(
        "¿cuánto debería costar un piso de 80 m2 en Tetuán?")
    assert "no hay modelo" in t.texto.lower()


# ---- datos -------------------------------------------------------------------------
def test_fuente_idealista():
    df = IdealistaSource().load()
    assert len(df) > 70_000 and df["external_id"].is_unique
    assert df["barrio"].notna().all() and df["distrito"].nunique() == 21
    med = df.groupby("barrio")["precio_rel_barrio"].median()
    assert med.between(0.99, 1.01).all()  # 1.0 = la mediana de cada barrio
