import logging
from typing import Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse
import httpx

from app.catalog import catalog_options, catalog_version, get_movie
from app.config import AI_SERVICE_URL
from app.database import get_watchlist_ids
from app.quiz import RUNTIME_OPTIONS, TONES, answers_summary, clean_answers, pick_questions, widened_pills
from app.templating import get_current_user, templates

router = APIRouter()
logger = logging.getLogger("uvicorn.error")  # il logger di uvicorn: la riga esce come "WARNING:" (gialla nel terminale)

# Tempi massimi del contratto: 1 s per collegarsi all'AI, 2 s per avere la risposta
AI_TIMEOUT = httpx.Timeout(2.0, connect=1.0)
DEFAULT_ERROR_MSG = "Recommendations are unavailable right now. Please try again in a moment."


# Si chiedono all'AI fino a 100 film in una volta sola; la pagina ne mostra 20 alla volta con "Load more"
AI_LIMIT = 100
PAGE_SIZE = 20


# Id dei film salvati dall'utente, per il cuore sulle schede; None se non ha fatto login (niente cuore)
def _saved_ids(request: Request) -> set[int] | None:
    user = get_current_user(request)
    return set(get_watchlist_ids(user["id"])) if user else None


# Film da non consigliare (exclude_ids): quelli della watchlist, finché l'interruttore "Hide movies
# already in my watchlist" è acceso (include_watchlist assente). Senza login non c'è una watchlist da togliere
def _exclude_ids(saved_ids: set[int] | None, include_watchlist: bool) -> list[int]:
    if saved_ids is None or include_watchlist:
        return []
    return sorted(saved_ids)


async def _call_ai_service(payload: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    global _version_checked
    try:
        async with httpx.AsyncClient(timeout=AI_TIMEOUT) as client:
            response = await client.post(f"{AI_SERVICE_URL}/recommend", json=payload)
            response.raise_for_status()
            data = response.json()
            if not _version_checked:
                await _check_catalog_version(client)
            return data, None
    except (httpx.HTTPError, ValueError):
        # L'AI potrebbe essere stata riavviata con un altro catalogo: alla prossima risposta si ricontrolla
        _version_checked = False
        return None, DEFAULT_ERROR_MSG


# Core e AI devono usare lo stesso catalogo (relazione di design, ADR 2). Alla prima risposta riuscita
# il Core legge la versione dell'AI da GET /health e, se è diversa dalla sua, scrive un avviso nel log.
# Il controllo non tocca mai l'utente: se /health non risponde si riprova alla risposta successiva
_version_checked = False


async def _check_catalog_version(client: httpx.AsyncClient) -> None:
    global _version_checked
    try:
        response = await client.get(f"{AI_SERVICE_URL}/health")
        response.raise_for_status()
        ai_version = response.json().get("catalog_version")
    except (httpx.HTTPError, ValueError, AttributeError):
        return
    _version_checked = True
    core_version = catalog_version()
    if core_version and ai_version != core_version:
        logger.warning(
            "Catalogo diverso tra Core (%s) e AI (%s): rigenera dataset/catalog e riavvia i servizi",
            core_version, ai_version,
        )


# Dagli id restituiti dall'AI ai film completi del catalogo, ognuno con il suo punteggio.
# Un id che il Core non conosce (catalogo diverso da quello dell'AI) viene saltato
def _hydrate_recommendations(results: list[dict] | None) -> list[dict]:
    hydrated = []
    for item in results or []:
        movie = get_movie(item["movie_id"])
        if movie is not None:
            hydrated.append({"movie": movie, "score": item["score"]})
    return hydrated


# "What do you like?" in tre momenti: si cerca un film (/similar), lo si conferma (?movie=id)
# e solo con "Find similar movies" (?movie=id&find=true) si chiedono i consigli all'AI.
# Aperta a tutti: il login serve solo per salvare i consigli nella watchlist.
@router.get("/similar", response_class=HTMLResponse)
async def similar(request: Request, movie: int | None = None, find: bool = False, include_watchlist: bool = False):
    selected = get_movie(movie) if movie is not None else None
    saved_ids = _saved_ids(request)
    recommendations: list[dict[str, Any]] = []
    ai_error: str | None = None

    # Il film scelto lo toglie già l'AI dai risultati
    if selected is not None and find:
        payload = {
            "mode": "similar",
            "movie_id": selected["id"],
            "exclude_ids": _exclude_ids(saved_ids, include_watchlist),
            "limit": AI_LIMIT,
        }
        data, ai_error = await _call_ai_service(payload)
        if data is not None:
            recommendations = _hydrate_recommendations(data.get("results"))

    return templates.TemplateResponse(
        request,
        "similar.html",
        {
            "title": "What do you like? - CineMatch",
            "movie": selected,
            "movie_id": movie,
            "find": find,
            "saved_ids": saved_ids,
            "include_watchlist": include_watchlist,
            "recommendations": recommendations,
            "page_size": PAGE_SIZE,
            "ai_error": ai_error,
        },
    )

# "Feeling lucky": un quiz a passi (tono, generi, anni, durata) con riepilogo finale.
# L'AI filtra con le risposte, ordina per tono e, se i film sono pochi, allenta i filtri.
# I valori del form arrivano come testo: un menu lasciato su "Any" manda un campo vuoto
@router.get("/feeling-lucky", response_class=HTMLResponse)
async def feeling_lucky(
    request: Request,
    tone: str = "",
    genres: list[str] = Query(default=[]),
    year_min: str = "",
    year_max: str = "",
    max_runtime: str = "",
    include_watchlist: bool = False,
    edit: bool = False,
):
    answers = clean_answers(tone, genres, year_min, year_max, max_runtime)
    saved_ids = _saved_ids(request)
    exclude_ids = _exclude_ids(saved_ids, include_watchlist)
    recommendations: list[dict] = []
    relaxed_filters: list[str] = []
    applied: dict = {}
    exact_count = 0
    ai_error: str | None = None
    form_error: str | None = None

    # Il form si invia sempre con un tono; con edit=1 ("Try different answers") si riapre il form già compilato
    submitted = bool(tone) and not edit
    if submitted and answers["tone"] is None:
        form_error = "Please choose a mood to get your recommendations."
        submitted = False

    if submitted:
        payload = {"mode": "quiz", **answers, "exclude_ids": exclude_ids, "limit": AI_LIMIT}
        data, ai_error = await _call_ai_service(payload)
        if data is not None:
            recommendations = _hydrate_recommendations(data.get("results"))
            relaxed_filters = data.get("relaxed_filters") or []
            applied = data.get("applied") or {}
            # Con filtri allentati il contratto prevede al massimo 20 film, quindi niente "Load more":
            # il Core lo garantisce comunque, anche se l'AI ne mandasse di più
            if relaxed_filters:
                recommendations = recommendations[:PAGE_SIZE]
            # Quanti dei primi film rispettano tutte le risposte; se l'AI non lo manda o manda null, tutti
            exact = data.get("exact_count")
            exact_count = len(recommendations) if exact is None else min(exact, len(recommendations))

    genre_options, decades = catalog_options()
    return templates.TemplateResponse(
        request,
        "feeling_lucky.html",
        {
            "title": "Feeling lucky? - CineMatch",
            "submitted": submitted,
            "edit": edit,
            "form_error": form_error,
            "questions": pick_questions(),
            "tones": TONES,
            "genre_options": genre_options,
            "decades": decades,
            "runtime_options": RUNTIME_OPTIONS,
            "answers": answers,
            "summary": answers_summary(answers) if submitted else [],
            "saved_ids": saved_ids,
            "include_watchlist": include_watchlist,
            "excluded_watchlist": bool(exclude_ids),
            "recommendations": recommendations,
            "page_size": PAGE_SIZE,
            "exact_count": exact_count,
            "relaxed_filters": relaxed_filters,
            "widened": widened_pills(relaxed_filters, applied),
            "ai_error": ai_error,
        },
    )