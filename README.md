# CineMatch

*English version: [README.en.md](README.en.md)*

Sistema di raccomandazione cinematografica (Progetto SAPD, Gruppo 27).

CineMatch consiglia film in due modi. In **"What do you like?"** si sceglie un film e si ricevono quelli più simili per trama, temi e regia, riordinati tenendo conto dei generi e del voto. In **"Feeling lucky"** si risponde a un breve quiz (atmosfera, generi, epoca, durata) e si ricevono i film più adatti all'atmosfera scelta. Chi si registra può salvare i film in una watchlist, segnarli come visti e consultare le statistiche dei propri gusti.

## Come è fatto

L'applicativo è composto da due servizi, ognuno nel suo container:

- **Core Service** (`core/`, porta 8000): l'unico punto di contatto con il browser. Pagine web, registrazione e login, watchlist e statistiche, ricerca nel catalogo, locandine da TMDB. Chiede i consigli all'AI e li mostra.
- **AI Recommendation Service** (`ai-service/`, porta 8001): calcola i consigli con gli embedding del modello `all-MiniLM-L6-v2`. Espone `POST /recommend` e `GET /health`, e non è raggiungibile dal browser.

I due servizi leggono lo stesso catalogo di 4743 film, generato una volta sola dal dataset TMDB 5000. Il contratto tra i due servizi (richieste, risposte, errori, toni del quiz, test) è in [`docs/ai-contract.md`](docs/ai-contract.md): è il riferimento per tutto ciò che questo file non spiega.

## Struttura del repository

```
CineMatch/
├── core/                 Core Service (FastAPI, Jinja2, SQLite)
│   ├── app/              codice: routers/, templates/, static/ e un modulo per responsabilità
│   ├── tests/            test del Core (pytest)
│   ├── .env.example      modello delle impostazioni
│   └── Dockerfile
├── ai-service/           AI Recommendation Service (FastAPI, NumPy, sentence-transformers)
│   ├── app/              codice: strategies/ (Strategy con Registry), catalogo, toni
│   ├── tests/            test dell'AI (pytest, mini catalogo finto)
│   └── Dockerfile
├── scripts/              generazione del catalogo e script di supporto
├── dataset/              CSV di TMDB 5000 e catalogo generato (non su git)
├── docs/ai-contract.md   contratto tra Core e AI
└── docker-compose.yml
```

## Prerequisiti

- **Python 3.14**: serve sempre per generare il catalogo, e per avviare i servizi senza Docker.
- **Docker Desktop** (o Docker Engine con Compose), per l'avvio con Docker.
- Il dataset **TMDB 5000 Movie Dataset** da [Kaggle](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata): i file `tmdb_5000_movies.csv` e `tmdb_5000_credits.csv`.
- Facoltativo: un token di [TMDB](https://www.themoviedb.org/settings/api) (API Read Access Token) per vedere le locandine.

I comandi sono scritti per Windows (PowerShell), dalla cartella principale del repository. Su macOS e Linux si usa `.venv/bin/python` al posto di `.venv\Scripts\python`.

## 1. Ambiente dell'AI e catalogo

Il catalogo si genera con il Python dell'AI Service, che ha già il modello e le librerie necessarie.

```powershell
cd ai-service
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..
```

`requirements-dev.txt` installa le dipendenze del servizio (PyTorch in versione solo CPU) più quelle dei test.

Poi si mettono i due CSV di Kaggle in `dataset/` e si genera il catalogo:

```powershell
ai-service\.venv\Scripts\python scripts\build_catalog.py
```

Lo script scrive in `dataset/catalog/` tre file: `catalog.csv` (i film), `embeddings.npy` (un vettore per film) e `meta.json` (versione, modello, numero di film). Al primo avvio scarica il modello; poi ci mette meno di un minuto. Con gli stessi CSV la versione del catalogo è sempre la stessa (`50ace13fc9b2`), e il Core controlla che coincida con quella dell'AI.

## 2. Impostazioni del Core

```powershell
copy core\.env.example core\.env
```

Nel file `core/.env`:

- `SECRET_KEY` è obbligatoria, di almeno 32 caratteri: senza, il Core non parte. Si genera con:

  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- `TMDB_TOKEN` è facoltativo: senza, al posto delle locandine compare un'immagine segnaposto.
- `COOKIE_SECURE` resta `false` in locale; va messo a `true` solo con HTTPS.

Niente spazi attorno a `=` e niente virgolette: Docker Compose le leggerebbe come parte del valore.

## 3a. Avvio con Docker

```powershell
docker compose up --build
```

La prima build scarica PyTorch e il modello e richiede alcuni minuti. Il sito è su <http://localhost:8000>. Per spegnere: `Ctrl+C`, oppure `docker compose down` se è avviato con `-d`.

Il catalogo viene montato in sola lettura nei due container; il database degli utenti sta nel volume Docker `cinematch-data` e sopravvive ai riavvii. La pagina di prova dell'AI è su <http://127.0.0.1:8001/docs>, solo dal PC. Il Core parte anche se l'AI è spenta: in quel caso le pagine dei consigli mostrano un messaggio e il resto del sito funziona.

## 3b. Avvio senza Docker

Serve l'ambiente del Core (quello dell'AI c'è già dal punto 1):

```powershell
cd core
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..
```

Come per l'AI, `requirements-dev.txt` installa le dipendenze del Core più quelle dei test.

Poi i due servizi, ognuno nel suo terminale:

```powershell
cd ai-service
.venv\Scripts\python -m uvicorn app.main:app --port 8001
```

```powershell
cd core
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

Il sito è su <http://localhost:8000>. Il Core cerca l'AI su `http://127.0.0.1:8001`; per un altro indirizzo si imposta `AI_SERVICE_URL` in `core/.env`.

## Test

```powershell
cd core
.venv\Scripts\python -m pytest
cd ..\ai-service
.venv\Scripts\python -m pytest
```

Il Core ha 175 test e l'AI 120. Nessuno dei due ha bisogno di Docker, del modello o di TMDB: il Core usa un'AI finta e un database temporaneo, l'AI un mini catalogo di 30 film inventati. I test del Core leggono il catalogo vero, quindi va generato prima (punto 1).

## Script di supporto

Si lanciano dalla cartella principale.

| Script | A cosa serve | Comando |
|---|---|---|
| `build_catalog.py` | genera il catalogo dal dataset (con `--catalog-only` solo `catalog.csv` e `meta.json`, senza embedding) | `ai-service\.venv\Scripts\python scripts\build_catalog.py` |
| `fake_ai.py` | AI finta, per vedere le pagine dei consigli senza il modello | `core\.venv\Scripts\python -m uvicorn --app-dir scripts fake_ai:app --port 8001` |
| `seed_watchlist.py` | riempie la watchlist di un utente già registrato, per provare filtri e statistiche | `cd core` e poi `.venv\Scripts\python ..\scripts\seed_watchlist.py nomeutente` |
| `check_similar.py` | confronta i consigli di "What do you like?" con quelli basati solo sulla somiglianza del contenuto, su tutto il catalogo | `ai-service\.venv\Scripts\python scripts\check_similar.py --out similar.txt` |
| `check_tones.py` | mostra i primi film di ogni tono del quiz e controlla che i toni non siano troppo simili tra loro | `ai-service\.venv\Scripts\python scripts\check_tones.py` |
| `check_latency.py` | misura i tempi di risposta dei consigli: calcolo, AI e pagina del Core (servono i servizi accesi) | `ai-service\.venv\Scripts\python scripts\check_latency.py` |

## Crediti

- Dati dei film: [TMDB 5000 Movie Dataset](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata) e, per le locandine, le API di [TMDB](https://www.themoviedb.org/). This product uses the TMDB API but is not endorsed or certified by TMDB.
- Modello degli embedding: [`all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) di [sentence-transformers](https://www.sbert.net/).
