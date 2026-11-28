FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    CATALOG_DIR=/data/catalog \
    HF_HOME=/opt/hf

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Il modello si scarica durante la build, non al primo avvio.
RUN python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')"
# Da qui in poi niente rete: se il modello mancasse, il servizio fallirebbe subito e in modo chiaro.
ENV HF_HUB_OFFLINE=1

COPY app ./app

RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8001
HEALTHCHECK --interval=15s --timeout=3s --start-period=60s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=2)"

# Il catalogo (dataset/catalog) si monta in sola lettura su /data/catalog.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001"]
