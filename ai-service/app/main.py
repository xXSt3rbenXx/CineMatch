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

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError

from app.catalog import Catalog
from app.config import default_catalog_dir
from app.schemas import Applied, RecommendRequest, RecommendResponse, ResultItem
from app.strategies import build_strategies
from app.tones import Encoder, compute_tone_scores, encode_tones, load_sentence_encoder

logger = logging.getLogger("ai-service")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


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

    @app.get("/health")
    def health(request: Request) -> dict:
        return {"status": "ok", "catalog_version": request.app.state.catalog.version}

    @app.post("/recommend", response_model=RecommendResponse)
    def recommend(body: RecommendRequest, request: Request) -> RecommendResponse:
        catalog: Catalog = request.app.state.catalog

        if body.mode == "similar":
            if body.movie_id not in catalog.id_to_index:
                raise HTTPException(status_code=404, detail="Movie not found in the catalog")
        else:
            unknown = [(i, g) for i, g in enumerate(body.genres) if g not in catalog.genre_masks]
            if unknown:                                        # 422 nel formato standard di FastAPI
                raise RequestValidationError([
                    {"type": "value_error", "loc": ("body", "genres", i),
                     "msg": f"Unknown genre '{g}'", "input": g}
                    for i, g in unknown
                ])

        result = request.app.state.strategies[body.mode].recommend(body)
        return RecommendResponse(
            results=[ResultItem(movie_id=movie_id, score=score) for movie_id, score in result.results],
            relaxed_filters=result.relaxed_filters,
            applied=Applied(**result.applied) if result.applied is not None else None,
        )

    return app


app = create_app()