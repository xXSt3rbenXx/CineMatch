from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
import httpx

from app.catalog import get_movie
from app.templating import templates

router = APIRouter()

AI_SERVICE_URL = os.getenv("AI_SERVICE_URL", "http://127.0.0.1:8001").rstrip("/")
AI_TIMEOUT = httpx.Timeout(connect=1.0, read=2.0, write=2.0, pool=1.0)
DEFAULT_ERROR_MSG = "I consigli non sono al momento disponibili. Riprova tra poco."


def _movie_id(movie: Any) -> int | None:
    if movie is None:
        return None
    if isinstance(movie, dict):
        return movie.get("id")
    return getattr(movie, "id", None)


def _get_watchlist_ids(request: Request) -> list[int]:
    """Recupera gli ID gia' in watchlist per l'utente loggato, oppure [] se anonimo."""
    user_id = request.session.get("user_id") if hasattr(request, "session") else None
    if not user_id:
        return []
    # TODO: collega qui la query SQLite per restituire i movie_id in watchlist di user_id
    return []


async def _call_ai_service(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Invia una richiesta POST /recommend all'AI Service con timeout e gestione errori."""
    try:
        async with httpx.AsyncClient(timeout=AI_TIMEOUT) as client:
            response = await client.post(f"{AI_SERVICE_URL}/recommend", json=payload)
            response.raise_for_status()
            return response.json(), None
    except (httpx.TimeoutException, httpx.RequestError, httpx.HTTPStatusError, ValueError):
        return None, DEFAULT_ERROR_MSG


def _hydrate_recommendations(raw_results: Any) -> list[dict[str, Any]]:
    """Mappa gli ID restituiti dall'AI Service sui metadati del catalogo in memoria."""
    if not isinstance(raw_results, list):
        return []

    hydrated: list[dict[str, Any]] = []
    for item in raw_results:
        if isinstance(item, dict):
            mid = item.get("movie_id")
            score = item.get("score")
        else:
            mid = item
            score = None

        if mid is None:
            continue

        movie_obj = get_movie(mid)
        if movie_obj is not None:
            hydrated.append({"movie": movie_obj, "score": score})

    return hydrated


# "What do you like?": l'utente sceglie un film, l'AI troverà quelli simili.
# Aperta a tutti: il login serve solo per salvare i consigli nella watchlist.
@router.get("/similar", response_class=HTMLResponse)
async def similar(request: Request, movie: int | None = None):
    selected = get_movie(movie) if movie is not None else None
    selected_id = _movie_id(selected)
    recommendations: list[dict[str, Any]] = []
    ai_error: str | None = None

    if selected_id is not None:
        exclude_ids = _get_watchlist_ids(request)
        if selected_id not in exclude_ids:
            exclude_ids.append(selected_id)

        payload = {
            "mode": "similar",
            "movie_id": selected_id,
            "exclude_ids": exclude_ids,
            "limit": 20,
        }
        data, ai_error = await _call_ai_service(payload)
        if data is not None:
            recommendations = _hydrate_recommendations(data.get("results"))

    # saved_ids=None: la scheda del film scelto non ha il cuore, serve solo come punto di partenza
    return templates.TemplateResponse(
        request,
        "similar.html",
        {
            "title": "What do you like? - CineMatch",
            "movie": selected,
            "movie_id": movie,
            "saved_ids": None,
            "recommendations": recommendations,
            "ai_error": ai_error,
        },
    )


# "Feeling lucky": filtri opzionali sui metadati, ordine per tono e rilassamento automatico dei filtri.
@router.get("/feeling-lucky", response_class=HTMLResponse)
async def feeling_lucky(
    request: Request,
    tone: str | None = None,
    genres: list[str] = Query(default=[]),
    year_min: int | None = None,
    year_max: int | None = None,
    max_runtime: int | None = None,
):
    clean_genres = [g.strip() for g in genres if g and g.strip()]
    submitted = any(
        val is not None
        for val in (tone, year_min, year_max, max_runtime)
    ) or bool(clean_genres)

    recommendations: list[dict[str, Any]] = []
    relaxed_filters: list[str] = []
    applied_filters: dict[str, Any] | None = None
    ai_error: str | None = None

    if submitted:
        payload = {
            "mode": "quiz",
            "tone": tone,
            "genres": clean_genres,
            "year_min": year_min,
            "year_max": year_max,
            "max_runtime": max_runtime,
            "exclude_ids": _get_watchlist_ids(request),
            "limit": 20,
        }
        data, ai_error = await _call_ai_service(payload)
        if data is not None:
            recommendations = _hydrate_recommendations(data.get("results"))
            relaxed_filters = data.get("relaxed_filters") or []
            applied_filters = data.get("applied")

    return templates.TemplateResponse(
        request,
        "feeling_lucky.html",
        {
            "title": "Feeling lucky - CineMatch",
            "submitted": submitted,
            "selected_tone": tone,
            "selected_genres": clean_genres,
            "year_min": year_min,
            "year_max": year_max,
            "max_runtime": max_runtime,
            "recommendations": recommendations,
            "relaxed_filters": relaxed_filters,
            "applied_filters": applied_filters,
            "ai_error": ai_error,
        },
    )