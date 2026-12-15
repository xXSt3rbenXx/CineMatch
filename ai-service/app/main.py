"""AI Recommendation Service: GET /health e POST /recommend (vedi docs/ai-contract.md).

Le route sono normali `def` (non `async def`): il calcolo con NumPy e' lavoro di CPU e dentro
un `async def` bloccherebbe l'unico thread che gestisce le richieste (anche /health).
FastAPI esegue le `def` in un thread a parte.
"""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.catalog import Catalog
from app.config import default_catalog_dir
from app.schemas import Applied, RecommendRequest, RecommendResponse, ResultItem
from app.strategies import build_strategies
from app.strategies.base import MovieNotFoundError, UnknownGenreError
from app.tones import Encoder, compute_tone_scores, encode_tones, load_sentence_encoder

logger = logging.getLogger("ai-service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

# Le chiamate riuscite a /health (l'healthcheck di Docker, ogni 30 s) non vanno nel log di uvicorn:
# coprirebbero le righe utili. Quelle fallite restano, e lo stato si vede con "docker compose ps"
class HideHealthChecks(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        # uvicorn passa: client, metodo, percorso, versione HTTP, codice di risposta
        args = record.args
        return not (isinstance(args, tuple) and len(args) == 5 and args[2] == "/health" and args[4] == 200)


logging.getLogger("uvicorn.access").addFilter(HideHealthChecks())

def create_app(catalog_dir: Path | None = None, encoder: Encoder | None = None) -> FastAPI:
    """`catalog_dir` e `encoder` si possono sostituire (nei test: mini catalogo e codificatore finto)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        started = time.perf_counter()
        catalog = Catalog.load(catalog_dir or default_catalog_dir())
        encode = encoder or load_sentence_encoder(catalog.model)   # stesso modello degli embedding
        tone_scores = compute_tone_scores(catalog, encode_tones(encode))
        app.state.catalog = catalog
        app.state.strategies = build_strategies(catalog, tone_scores)
        logger.info("Catalogo %s: %d film, anni %d-%d, durata max %d min, %d generi (%.1f s)",
                    catalog.version, len(catalog), catalog.min_year, catalog.max_year,
                    catalog.max_runtime, len(catalog.genres), time.perf_counter() - started)
        yield

    app = FastAPI(title="CineMatch AI Service", lifespan=lifespan)

    # Gli errori delle strategie diventano le risposte del contratto (§3): la route non deve conoscerli
    @app.exception_handler(MovieNotFoundError)
    async def movie_not_found(request: Request, exc: MovieNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(UnknownGenreError)
    async def unknown_genre(request: Request, exc: UnknownGenreError) -> JSONResponse:
        # Stesso formato dei 422 automatici di FastAPI, con la posizione di ogni genere sbagliato
        errors = [
            {"type": "value_error", "loc": ("body", "genres", i), "msg": f"Unknown genre '{genre}'", "input": genre}
            for i, genre in exc.unknown
        ]
        return await request_validation_exception_handler(request, RequestValidationError(errors))

    @app.get("/health")
    def health(request: Request) -> dict:
        return {"status": "ok", "catalog_version": request.app.state.catalog.version}

    @app.post("/recommend", response_model=RecommendResponse)
    def recommend(body: RecommendRequest, request: Request) -> RecommendResponse:
        # Context dello Strategy: la strategia la sceglie il dizionario, senza if sul mode (contratto, §7)
        result = request.app.state.strategies[body.mode].recommend(body)
        return RecommendResponse(
            results=[ResultItem(movie_id=movie_id, score=score) for movie_id, score in result.results],
            relaxed_filters=result.relaxed_filters,
            exact_count=result.exact_count,
            applied=Applied(**result.applied) if result.applied is not None else None,
        )

    return app


app = create_app()