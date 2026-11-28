# AI Recommendation Service

Servizio stateless di CineMatch: `GET /health` e `POST /recommend` (strategie `similar` e `quiz`).
Il contratto con il Core è in `docs/ai-contract.md` (riferimento unico: chi lo cambia avvisa gli altri).

## Avvio in locale (dalla cartella ai-service)

```
python -m venv .venv
.venv\Scripts\activate          # Windows  (su Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
python ../scripts/build_catalog.py     # una tantum: genera dataset/catalog (completo, non --catalog-only)
uvicorn app.main:app --port 8001
```

Il catalogo si cerca in `CATALOG_DIR`, o in `<radice>/dataset/catalog` se la variabile non c'è.
Il modello dei toni è quello scritto in `meta.json` (lo stesso degli embedding dei film).

## Test (devono passare prima di ogni push)

```
pip install -r requirements-dev.txt     # con il .venv attivo; per i test non serve PyTorch
pytest
```

I test usano un mini catalogo e embedding finti (`tests/helpers.py`): non caricano il modello.
Ogni nuova funzione o caso particolare va accompagnato dal suo test.

## Verifica dei toni

Con il modello vero e il catalogo generato:

```
python ../scripts/check_tones.py
```

## Docker (nel docker-compose del repository)

```yaml
  ai:
    build: ./ai-service
    volumes:
      - ./dataset/catalog:/data/catalog:ro
    healthcheck:
      test: ["CMD", "python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=2)"]
      interval: 15s
      timeout: 3s
      retries: 5
      start_period: 60s
```

Il Core lo raggiunge con `AI_SERVICE_URL=http://ai:8001` e **non** deve avere un `depends_on` bloccante.

## Struttura

- `app/main.py`: route `def` (non `async def`), avvio, errori 404/422
- `app/catalog.py`: carica catalogo, embedding e versione; calcola generi validi, anni e durata massima
- `app/schemas.py`: validazione della richiesta
- `app/strategies/`: `similar.py`, `quiz.py` e il Registry (`__init__.py`): per aggiungere una strategia, una classe e una riga
- `app/tones.py`: chiavi e frasi dei toni, calcolati una sola volta all'avvio
- `../scripts/check_tones.py`: verifica delle frasi dei toni (insieme agli altri script del repository)
