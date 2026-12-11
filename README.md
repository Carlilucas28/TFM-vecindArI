# vecindArI · asistente conversacional de pisos en Madrid

Prototipo de TFM (código interno: `pisochat`): un asistente de chat, pensado para integrarse en un portal inmobiliario,
que **busca pisos**, **estima su precio con un modelo de machine learning** y **resume el
mercado de una zona**, a partir de lo que el usuario escribe en lenguaje natural.

Usa **anuncios reales**: 74.810 pisos en venta en Madrid capital del dataset
[idealista18](https://github.com/paezha/idealista18) (año 2018, licencia ODbL 1.0).

## Qué puede hacer

| El usuario escribe… | Herramienta | Qué ocurre |
|---|---|---|
| «2 habitaciones en Chamberí, cerca del metro, hasta 400.000 €» | `actualizar_busqueda` | Filtros → SQL → listado de pisos |
| «un chollo con terraza en Salamanca» | `actualizar_busqueda` | Pisos ≥ 15 % por debajo de lo que estima el modelo |
| «¿cuánto debería costar un piso de 80 m² en Tetuán?» | `estimar_precio` | Predicción de LightGBM + explicación SHAP |
| «¿está caro el piso 3?» | `estimar_precio` | Compara el precio pedido con el estimado |
| «¿cuánto cuesta el m² en Retiro?» | `estadisticas_zona` | Indicadores de la zona (vista SQL) |

## Arquitectura

```
mensaje ──► Claude (tool calling, elige herramienta) ──┬─► actualizar_busqueda ─► SQL ─► listado
            │ si falla: modo reglas                    ├─► estimar_precio ─────► modelo LightGBM
            └─► trazas: tokens, latencia, coste         └─► estadisticas_zona ──► vista SQL
```

* **El LLM decide qué hacer y con qué datos; el código lo ejecuta.** Claude nunca escribe SQL
  ni inventa pisos o precios: devuelve argumentos validados con Pydantic, y la búsqueda (SQL
  parametrizado) y la estimación (modelo entrenado) son deterministas.
* **Lenguaje vago → filtros medibles** (`src/pisochat/vago.py`): «cerca del metro» (≤ 500 m),
  «céntrico», «moderno», «que no sea un bajo», «chollo»… Reglas y Claude usan los mismos umbrales.
* **Modo reglas** sin clave de API: plan B si Claude falla y línea base de la evaluación.
* **Solo habla de pisos**: cualquier otro tema recibe una respuesta fija que reconduce al uso
  del asistente.
* **Precios anómalos ocultos por defecto** (menos del 60 % de lo estimado: nudas propiedades,
  errores); se muestran si el usuario lo pide. Orden por defecto: mejor precio respecto a lo
  estimado; «el más caro primero», «los más grandes primero», etc. lo cambian.

## Arranque rápido

```bash
pip install -r requirements.txt
streamlit run app.py      # la primera vez crea data/pisos.db (unos segundos)
```

Para usar Claude (si no, funciona en modo reglas):

```bash
export ANTHROPIC_API_KEY=sk-ant-...        # PowerShell: $env:ANTHROPIC_API_KEY="sk-ant-..."
export PISOCHAT_MODEL=claude-haiku-5-5     # opcional
```

Con Docker:

```bash
docker build -t pisochat .
docker run -p 8501:8501 -e ANTHROPIC_API_KEY=sk-ant-... pisochat
```

## Interfaz

* `app.py`: flujo de la app (Streamlit): asistente en la barra lateral, portada y resultados.
* `src/pisochat/ui.py`: piezas visuales sin estado: iconos SVG, tarjetas de piso, el medidor
  «precio pedido vs. valor estimado» y los mapas (pydeck). Como el dataset no trae fotos, cada
  piso se ilustra con una fachada esquemática generada a partir de sus datos (planta resaltada,
  ático, obra nueva…), indicando siempre que es una ilustración.
* `assets/estilo.css`: estilos; `.streamlit/config.toml`: tema (colores, radios, fuentes).
* `static/fonts/`: Plus Jakarta Sans y Fraunces (licencia OFL), servidas en local: la app se ve
  igual sin conexión. Los mapas dibujan los barrios desde `data/barrios_madrid.geojson`, así que
  también funcionan sin el mapa base de CARTO.

## Modelo de precio (machine learning)

```bash
pip install -r requirements-dev.txt
python scripts/entrenar_modelo_precio.py          # ~20-30 min; --rapido para una prueba
mlflow ui --backend-store-uri sqlite:///mlflow.db # ver experimentos y el modelo registrado
```

Compara con validación cruzada (5 particiones) una referencia sin aprendizaje (mediana de
€/m² del barrio × m²), regresión lineal (Ridge), Random Forest y LightGBM; ajusta los
hiperparámetros de LightGBM con búsqueda aleatoria; registra todo en **MLflow** (incluido el
Model Registry); y guarda el modelo en `models/` en formato nativo de LightGBM. Resultados en
`models/metricas.json` y análisis en `notebooks/02_modelo_precio.ipynb` (error, SHAP).

## LLMOps

Cada llamada a Claude queda trazada en `logs/llm_trazas.jsonl` (modelo, latencia, tokens,
coste en USD, herramienta elegida, errores; el texto del usuario no se guarda). La app muestra
un resumen en la barra lateral. Precios por millón de tokens en `src/pisochat/llmops.py`.

## Evaluación

```bash
python eval/run_eval.py --extractor rules
python eval/run_eval.py --extractor claude [--model claude-sonnet-5-5]   # con clave
```

* `eval/queries.jsonl` (45): filtros que deben quedar tras cada mensaje, incluida conversación.
* `eval/routing.jsonl` (20): herramienta que debe elegir el asistente.
* Mide exact match, acierto por campo, acierto de enrutado y, con Claude, latencia, tokens y
  coste por 1.000 consultas. Cada ejecución se registra en MLflow (`evaluacion_asistente`).

Modo reglas: filtros 39/45 (87 %), enrutado 17/20 (85 %). Las consultas se escribieron
después de las reglas, sin ajustarlas a ellas.

## Integración continua

`.github/workflows/ci.yml` (GitHub Actions), en cada *push*: tests, evaluación con umbral de
calidad (falla si el exact match baja del 80 %) y construcción y arranque de la imagen Docker.

## Estructura

| Ruta | Qué hace |
|---|---|
| `app.py` | Interfaz Streamlit: chat, tarjetas, mapa, métricas LLMOps |
| `src/pisochat/schema.py` | `Listing`, `SearchFilters`, `FilterUpdate`, `ConsultaPrecio`, `ConsultaZona` |
| `src/pisochat/extractor.py` | `ClaudeExtractor` (3 herramientas), `RuleBasedExtractor`, `ResilientExtractor` |
| `src/pisochat/dialogue.py` | Conversación: búsqueda, respuestas de precio y de zona |
| `src/pisochat/modelo.py` | Carga del modelo, predicción y explicación SHAP |
| `src/pisochat/llmops.py` | Trazas, tokens, latencia y coste |
| `src/pisochat/vago.py` | Umbrales del lenguaje vago |
| `src/pisochat/repository.py` | SQLite, vista `v_resumen_barrio`, resumen de zona |
| `src/pisochat/geo.py` | 21 distritos, 134 barrios, zonas y alias |
| `src/pisochat/sources/` | `ListingSource` e `IdealistaSource` |
| `scripts/preparar_idealista18.py` | Descarga y limpieza de los datos |
| `scripts/entrenar_modelo_precio.py` | Entrenamiento, comparación, MLflow |
| `notebooks/01_eda_idealista18.ipynb` | Análisis exploratorio |
| `notebooks/02_modelo_precio.ipynb` | Comparación de modelos, error y SHAP |
| `eval/` | Conjuntos y script de evaluación |
| `tests/` | Tests (`pytest`) |
| `Dockerfile`, `.github/workflows/ci.yml` | Contenedor e integración continua |

## Limitaciones

Precios de oferta de 2018; solo venta y solo Madrid capital; sin texto ni fotos de los anuncios;
algunas variables las declara el anunciante; validación cruzada aleatoria (no espacial).
