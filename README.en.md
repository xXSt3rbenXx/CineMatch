# CineMatch

*Versione italiana: [README.md](README.md)*

Movie recommendation system (SAPD project, Group 27).

CineMatch recommends movies in two ways. In **"What do you like?"** you pick a movie and get the most similar ones by plot, themes and director, reordered taking genres and rating into account. In **"Feeling lucky"** you answer a short quiz (mood, genres, era, length) and get the movies that best match the chosen mood. Registered users can save movies to a watchlist, mark them as watched and look at statistics about their taste.

## How it works

The application is made of two services, each in its own container:

- **Core Service** (`core/`, port 8000): the only point of contact with the browser. Web pages, sign-up and login, watchlist and statistics, catalog search, posters from TMDB. It asks the AI for recommendations and displays them.
- **AI Recommendation Service** (`ai-service/`, port 8001): computes recommendations with embeddings from the `all-MiniLM-L6-v2` model. It exposes `POST /recommend` and `GET /health`, and cannot be reached from the browser.

Both services read the same catalog of 4743 movies, generated once from the TMDB 5000 dataset. The contract between the two services (requests, responses, errors, quiz tones, tests) is in [`docs/ai-contract.md`](docs/ai-contract.md) (in Italian): it is the reference for everything this file does not explain.

## Repository layout

```
CineMatch/
├── core/                 Core Service (FastAPI, Jinja2, SQLite)
│   ├── app/              code: routers/, templates/, static/ and one module per responsibility
│   ├── tests/            Core tests (pytest)
│   ├── .env.example      settings template
│   └── Dockerfile
├── ai-service/           AI Recommendation Service (FastAPI, NumPy, sentence-transformers)
│   ├── app/              code: strategies/ (Strategy with Registry), catalog, tones
│   ├── tests/            AI tests (pytest, small fake catalog)
│   └── Dockerfile
├── scripts/              catalog generation and support scripts
├── dataset/              TMDB 5000 CSV files and, after the build, the generated catalog (catalog/, not in git)
├── docs/ai-contract.md   contract between Core and AI
└── docker-compose.yml
```

## Requirements

- **Python 3.14**: always needed to generate the catalog, and to run the services without Docker.
- **Docker Desktop** (or Docker Engine with Compose), to run with Docker.
- The **TMDB 5000 Movie Dataset** is already in `dataset/` (source: [Kaggle](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata)), no download needed.
- Optional: a [TMDB](https://www.themoviedb.org/settings/api) token (API Read Access Token) to see the posters.

Commands are written for Windows (PowerShell), from the repository root. On macOS and Linux use `.venv/bin/python` instead of `.venv\Scripts\python`.

## 1. AI environment and catalog

The catalog is generated with the AI Service's Python, which already has the model and the required libraries.

```powershell
cd ai-service
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..
```

`requirements-dev.txt` installs the service dependencies (CPU-only PyTorch) plus the test dependencies.

Then generate the catalog from the two CSV files in `dataset/`:

```powershell
ai-service\.venv\Scripts\python scripts\build_catalog.py
```

The script writes three files to `dataset/catalog/`: `catalog.csv` (the movies), `embeddings.npy` (one vector per movie) and `meta.json` (version, model, number of movies). On the first run it downloads the model; after that it takes less than a minute. With the same CSV files the catalog version is always the same (`50ace13fc9b2`), and the Core checks that it matches the AI's.

## 2. Core settings

```powershell
copy core\.env.example core\.env
```

In `core/.env`:

- `SECRET_KEY` is required, at least 32 characters long: without it the Core does not start. Generate it with:

  ```powershell
  python -c "import secrets; print(secrets.token_urlsafe(48))"
  ```

- `TMDB_TOKEN` is optional: without it, a placeholder image is shown instead of the posters.
- `COOKIE_SECURE` stays `false` locally; set it to `true` only with HTTPS.

No spaces around `=` and no quotes: Docker Compose would read them as part of the value.

## 3a. Running with Docker

```powershell
docker compose up --build
```

The first build downloads PyTorch and the model and takes a few minutes. The site is at <http://localhost:8000>. To stop it: `Ctrl+C`, or `docker compose down` if it was started with `-d`.

The catalog is mounted read-only in both containers; the user database lives in the Docker volume `cinematch-data` and survives restarts. The AI's test page is at <http://127.0.0.1:8001/docs>, from your own machine only. The Core starts even if the AI is down: in that case the recommendation pages show a message and the rest of the site works.

## 3b. Running without Docker

You need the Core environment (the AI one is already there from step 1):

```powershell
cd core
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
cd ..
```

As for the AI, `requirements-dev.txt` installs the Core dependencies plus the test dependencies.

Then the two services, each in its own terminal:

```powershell
cd ai-service
.venv\Scripts\python -m uvicorn app.main:app --port 8001
```

```powershell
cd core
.venv\Scripts\python -m uvicorn app.main:app --port 8000
```

The site is at <http://localhost:8000>. The Core looks for the AI at `http://127.0.0.1:8001`; for a different address set `AI_SERVICE_URL` in `core/.env`.

## Tests

```powershell
cd core
.venv\Scripts\python -m pytest
cd ..\ai-service
.venv\Scripts\python -m pytest
```

The Core has 175 tests and the AI 120. Neither needs Docker, the model or TMDB: the Core uses a fake AI and a temporary database, the AI a small catalog of 30 made-up movies. The Core tests read the real catalog, so generate it first (step 1).

## Support scripts

Run them from the repository root.

| Script | What it is for | Command |
|---|---|---|
| `build_catalog.py` | generates the catalog from the dataset (with `--catalog-only` just `catalog.csv` and `meta.json`, without embeddings) | `ai-service\.venv\Scripts\python scripts\build_catalog.py` |
| `fake_ai.py` | fake AI, to see the recommendation pages without the model | `core\.venv\Scripts\python -m uvicorn --app-dir scripts fake_ai:app --port 8001` |
| `seed_watchlist.py` | fills the watchlist of an already registered user, to try filters and statistics | `cd core`, then `.venv\Scripts\python ..\scripts\seed_watchlist.py username` |
| `check_similar.py` | compares the "What do you like?" recommendations with those based on content similarity alone, over the whole catalog | `ai-service\.venv\Scripts\python scripts\check_similar.py --out similar.txt` |
| `check_tones.py` | shows the top movies for each quiz tone and checks that the tones are not too similar to each other | `ai-service\.venv\Scripts\python scripts\check_tones.py` |
| `check_latency.py` | measures recommendation response times: computation, AI and Core page (the services must be running) | `ai-service\.venv\Scripts\python scripts\check_latency.py` |

## Credits

- Movie data: the [TMDB 5000 Movie Dataset](https://www.kaggle.com/datasets/tmdb/tmdb-movie-metadata) and, for posters, the [TMDB](https://www.themoviedb.org/) APIs. This product uses the TMDB API but is not endorsed or certified by TMDB.
- Embedding model: [`all-MiniLM-L6-v2`](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) from [sentence-transformers](https://www.sbert.net/).
