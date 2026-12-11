# Imagen de la aplicación PisoChat (Streamlit)
#   docker build -t pisochat .
#   docker run -p 8501:8501 -e ANTHROPIC_API_KEY=sk-ant-... pisochat
FROM python:3.13-slim

# libgomp1: la necesita LightGBM para ejecutarse
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY src/ src/
COPY app.py pyproject.toml ./
COPY .streamlit/ .streamlit/
COPY assets/ assets/
COPY static/ static/
COPY data/idealista18_madrid_venta.csv data/precio_estimado_oof.csv data/barrios_madrid.geojson data/
COPY models/modelo_precio.txt.gz models/modelo_precio_meta.json models/

# La base SQLite se crea al primer arranque dentro del contenedor
ENV PISOCHAT_DB=/app/data/pisos.db \
    PYTHONUNBUFFERED=1 \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false
EXPOSE 8501
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8501/_stcore/health')"
CMD ["streamlit", "run", "app.py", "--server.address=0.0.0.0", "--server.port=8501", "--server.headless=true"]
