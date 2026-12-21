from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx
import pandas as pd

from app.catalog import CATALOG_PATH
from app.main import app


def test_feeling_lucky_get_form_renders():
    with TestClient(app) as client:
        response = client.get("/feeling-lucky")

    assert response.status_code == 200
    assert "Feeling lucky" in response.text
    assert 'name="tone"' in response.text


def test_feeling_lucky_forwards_filters_and_shows_relaxed_notice():
    mock_payload = {
        "results": [{"movie_id": 550, "score": 0.842}],
        "relaxed_filters": ["runtime"],
        "applied": {
            "genres": ["Drama"],
            "year_min": 1990,
            "year_max": 2020,
            "max_runtime": None,
        },
    }
    mock_call = AsyncMock(return_value=(mock_payload, None))

    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        with TestClient(app) as client:
            response = client.get(
                "/feeling-lucky",
                params={
                    "tone": "mind_bending",
                    "genres": ["Drama"],
                    "year_min": 1990,
                    "year_max": 2020,
                    "max_runtime": 95,
                },
            )

    assert response.status_code == 200
    assert '<span class="chip widened-chip">Any length</span>' in response.text

    mock_call.assert_awaited_once()
    sent_payload = mock_call.await_args.args[0]
    assert sent_payload["mode"] == "quiz"
    assert sent_payload["tone"] == "mind_bending"
    assert sent_payload["genres"] == ["Drama"]
    assert sent_payload["year_min"] == 1990
    assert sent_payload["year_max"] == 2020
    assert sent_payload["max_runtime"] == 95


def test_feeling_lucky_degrades_gracefully_on_ai_error():
    mock_call = AsyncMock(
        return_value=(None, "Recommendations are unavailable right now. Please try again in a moment.")
    )

    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        with TestClient(app) as client:
            response = client.get("/feeling-lucky", params={"tone": "light"})

    assert response.status_code == 200
    assert "Recommendations are unavailable right now" in response.text


def test_similar_degrades_gracefully_on_timeout():
    async def raise_timeout(*args, **kwargs):
        raise httpx.TimeoutException("timeout")

    with patch("httpx.AsyncClient.post", new=raise_timeout):
        with TestClient(app) as client:
            response = client.get("/similar", params={"movie": 550, "find": "true"})

    assert response.status_code == 200
    assert "Recommendations are unavailable right now" in response.text


# Un AI finto che consiglia due film: Il cavaliere oscuro (73%) e Pulp Fiction (50%)
FAKE_AI = {"results": [{"movie_id": 155, "score": 0.734}, {"movie_id": 680, "score": 0.5}], "relaxed_filters": [], "applied": None}


# Da non loggati: le nostre schede con percentuale e locandina giusta, niente cuore, invito al login che riporta qui
def test_similar_cards_without_login(client):
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(FAKE_AI, None))):
        text = client.get("/similar", params={"movie": 157336, "find": "true"}).text
    assert "73% match" in text and "50% match" in text
    assert "% mood" not in text
    assert "/api/poster/155" in text
    assert 'action="/watchlist/add"' not in text
    assert "/login?next_url=/similar%3Fmovie%3D157336%26find%3Dtrue" in text


# Da loggati: cuore sui consigli (pieno per i film già salvati), ma non sul film scelto
def test_recommendations_heart_with_login(client):
    client.post("/register", data={"username": "hearts", "password": "password123"})
    client.post("/watchlist/add", data={"movie_id": 680})
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(FAKE_AI, None))):
        similar = client.get("/similar", params={"movie": 157336, "find": "true"}).text
        lucky = client.get("/feeling-lucky", params={"tone": "light"}).text
    assert similar.count('action="/watchlist/add"') == 1
    assert similar.count('action="/watchlist/remove"') == 1
    assert "to save these movies" not in similar
    assert "73% mood" in lucky and 'action="/watchlist/remove"' in lucky

# Da loggati la watchlist va in exclude_ids, a meno che non si spenga "Hide movies already in my watchlist"
def test_exclude_watchlist_unless_included(client):
    client.post("/register", data={"username": "excl", "password": "password123"})
    client.post("/watchlist/add", data={"movie_id": 680})
    client.post("/watchlist/add", data={"movie_id": 13})
    mock_call = AsyncMock(return_value=(FAKE_AI, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        page = client.get("/similar", params={"movie": 157336, "find": "true"}).text
        assert mock_call.await_args.args[0]["exclude_ids"] == [13, 680]
        client.get("/similar", params={"movie": 157336, "find": "true", "include_watchlist": "true"})
        assert mock_call.await_args.args[0]["exclude_ids"] == []
        client.get("/feeling-lucky", params={"tone": "light"})
        assert mock_call.await_args.args[0]["exclude_ids"] == [13, 680]
        client.get("/feeling-lucky", params={"tone": "light", "include_watchlist": "true"})
        assert mock_call.await_args.args[0]["exclude_ids"] == []
    assert "Hide movies already in my watchlist" in page and 'aria-checked="true"' in page
    assert page.index("Movies like") < page.index("Hide movies already in my watchlist")


# Senza login non c'è una watchlist: niente casella e exclude_ids vuoto
def test_no_exclude_without_login(client):
    mock_call = AsyncMock(return_value=(FAKE_AI, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        page = client.get("/similar", params={"movie": 157336, "find": "true"}).text
    assert mock_call.await_args.args[0]["exclude_ids"] == []
    assert "Hide movies already in my watchlist" not in page


# Senza tono (o con uno sconosciuto) si resta sul form con un messaggio, senza chiamare l'AI
def test_quiz_without_valid_tone(client):
    mock_call = AsyncMock(return_value=(FAKE_AI, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        text = client.get("/feeling-lucky", params={"tone": "adrenaline"}).text
    mock_call.assert_not_awaited()
    assert "Please choose a mood" in text and 'name="tone"' in text


# "Try different answers" (edit=1) riapre il form già compilato, senza chiamare l'AI
def test_quiz_edit_reopens_form(client):
    mock_call = AsyncMock(return_value=(FAKE_AI, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        text = client.get("/feeling-lucky", params={"tone": "dark", "genres": ["Crime"], "edit": "true"}).text
    mock_call.assert_not_awaited()
    assert 'data-start="review"' in text
    assert 'value="dark" checked' in text and 'value="Crime" selected' in text


# Prima i film esatti, poi quelli trovati allentando i filtri, con la frase su cosa è stato allentato
def test_quiz_exact_and_widened_sections(client):
    client.post("/register", data={"username": "sections", "password": "password123"})
    client.post("/watchlist/add", data={"movie_id": 13})
    answer = dict(FAKE_AI, exact_count=1, relaxed_filters=["years"],
                  applied={"genres": [], "year_min": 1980, "year_max": 2019, "max_runtime": None})
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(answer, None))):
        text = client.get("/feeling-lucky", params={"tone": "tense", "year_min": "1990", "year_max": "2009"}).text
    assert text.index("Matches all your answers") < text.index("73% mood") < text.index("Expanding your search a bit")
    # L'interruttore sta una volta sola, sotto il primo titolo
    assert text.count("Hide movies already in my watchlist") == 1
    assert text.index("Matches all your answers") < text.index("Hide movies already in my watchlist") < text.index("73% mood")
    assert text.index("Expanding your search a bit") < text.index("50% mood")
    # Nel quiz il bollino dice "mood", sia sugli esatti sia sugli allentati: lo score misura solo il tono
    assert "% match" not in text
    assert "Only 1 movie matched all your answers. We widened:" in " ".join(text.split())
    assert '<span class="chip widened-chip">1980s – 2010s</span>' in text
    # La watchlist era esclusa: in fondo, dopo i film, il suggerimento per includerla
    assert text.index("50% mood") < text.index("may already be in your watchlist")

# exact_count null (in "similar" e finché il quiz dell'AI non lo riempie): tutti i film contano come esatti
def test_quiz_exact_count_null(client):
    answer = dict(FAKE_AI, exact_count=None)
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(answer, None))):
        response = client.get("/feeling-lucky", params={"tone": "light"})
    assert response.status_code == 200
    assert "73% mood" in response.text and "Expanding your search a bit" not in response.text


# Scelto il film, la pagina chiede conferma senza chiamare l'AI; con find=true arrivano i consigli
# e il film è bloccato: niente barra di ricerca, solo "Choose another movie"
def test_similar_confirm_then_find(client):
    mock_call = AsyncMock(return_value=(FAKE_AI, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        confirm = client.get("/similar", params={"movie": 157336}).text
        mock_call.assert_not_awaited()
        results = client.get("/similar", params={"movie": 157336, "find": "true"}).text
    mock_call.assert_awaited_once()
    assert "Find similar movies" in confirm and "find=true" in confirm and 'id="search"' in confirm
    assert 'id="search"' not in results and "Choose another movie" in results and "73% match" in results
    assert results.index("Your pick") < results.index("Movies like <em>Interstellar</em>")

# "Log in" e "Register" dell'header riportano alla pagina in cui si era, con gli stessi consigli
def test_header_login_returns_here(client):
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(FAKE_AI, None))):
        text = client.get("/feeling-lucky", params={"tone": "light"}).text
    assert 'href="/login?next_url=/feeling-lucky%3Ftone%3Dlight" class="nav-link"' in text
    assert 'href="/register?next_url=/feeling-lucky%3Ftone%3Dlight" class="nav-button"' in text
    assert 'href="/login" class="nav-link"' in client.get("/").text


# Load more: si chiedono 100 film; con più di 20 la lista ha "Showing x of y", "Load more" e "Back to top"
def test_similar_asks_100_and_pages(client):
    ids = pd.read_csv(CATALOG_PATH, usecols=["id"])["id"].head(25).tolist()
    answer = dict(FAKE_AI, results=[{"movie_id": i, "score": 0.5} for i in ids])
    mock_call = AsyncMock(return_value=(answer, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        text = client.get("/similar", params={"movie": 157336, "find": "true"}).text
    assert mock_call.await_args.args[0]["limit"] == 100
    assert 'data-load-more="20"' in text and "Showing 25 of 25" in text
    assert 'id="results"' in text and 'href="#results"' in text
    # Con 20 film o meno niente Load more
    with patch("app.routers.recommend._call_ai_service", new=AsyncMock(return_value=(FAKE_AI, None))):
        assert "data-load-more" not in client.get("/similar", params={"movie": 157336, "find": "true"}).text


# Quiz con filtri allentati: al massimo 20 film e niente Load more, anche se l'AI ne mandasse di più
def test_quiz_relaxed_never_pages(client):
    ids = pd.read_csv(CATALOG_PATH, usecols=["id"])["id"].head(25).tolist()
    answer = {"results": [{"movie_id": i, "score": 0.5} for i in ids], "relaxed_filters": ["runtime"],
              "exact_count": 3, "applied": {"genres": [], "year_min": None, "year_max": None, "max_runtime": None}}
    mock_call = AsyncMock(return_value=(answer, None))
    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        text = client.get("/feeling-lucky", params={"tone": "light", "max_runtime": "95"}).text
    assert mock_call.await_args.args[0]["limit"] == 100
    assert text.count('class="movie-card') == 20
    assert "data-load-more" not in text and "Load more" not in text


# Controllo della versione del catalogo (ADR 2): l'AI risponde a /recommend con FAKE_AI e a /health con la versione data
def _fake_ai(health_version=None, health_fails=False):
    request = httpx.Request("GET", "http://ai")

    async def post(*args, **kwargs):
        return httpx.Response(200, json=FAKE_AI, request=request)

    async def get(*args, **kwargs):
        if health_fails:
            raise httpx.ConnectError("health non raggiungibile")
        return httpx.Response(200, json={"status": "ok", "catalog_version": health_version}, request=request)

    return post, AsyncMock(side_effect=get)


SIMILAR = {"movie": 550, "find": "true"}


# Versione diversa: un avviso, e /health si chiede una volta sola anche con più consigli
def test_catalog_version_mismatch_warns_once(client, monkeypatch, caplog):
    from app.routers import recommend
    monkeypatch.setattr(recommend, "_version_checked", False)
    post, get = _fake_ai(health_version="altra-versione")
    with patch("httpx.AsyncClient.post", new=post), patch("httpx.AsyncClient.get", new=get):
        client.get("/similar", params=SIMILAR)
        client.get("/similar", params=SIMILAR)
    assert get.await_count == 1
    warnings = [r for r in caplog.records if "Catalogo diverso" in r.getMessage()]
    assert len(warnings) == 1 and "altra-versione" in warnings[0].getMessage()


# Stessa versione: nessun avviso
def test_catalog_version_match_no_warning(client, monkeypatch, caplog):
    from app.catalog import catalog_version
    from app.routers import recommend
    monkeypatch.setattr(recommend, "_version_checked", False)
    post, get = _fake_ai(health_version=catalog_version())
    with patch("httpx.AsyncClient.post", new=post), patch("httpx.AsyncClient.get", new=get):
        text = client.get("/similar", params=SIMILAR).text
    assert get.await_count == 1 and recommend._version_checked
    assert "Catalogo diverso" not in caplog.text
    assert "73% match" in text


# /health che non risponde: i consigli arrivano lo stesso e si riprova alla volta dopo;
# dopo una chiamata fallita all'AI il controllo si rifà
def test_catalog_version_retried(client, monkeypatch):
    from app.routers import recommend
    monkeypatch.setattr(recommend, "_version_checked", False)
    post, get = _fake_ai(health_fails=True)
    with patch("httpx.AsyncClient.post", new=post), patch("httpx.AsyncClient.get", new=get):
        assert "73% match" in client.get("/similar", params=SIMILAR).text
        client.get("/similar", params=SIMILAR)
    assert get.await_count == 2 and not recommend._version_checked

    monkeypatch.setattr(recommend, "_version_checked", True)

    async def post_fails(*args, **kwargs):
        raise httpx.ConnectError("AI spenta")

    with patch("httpx.AsyncClient.post", new=post_fails):
        client.get("/similar", params=SIMILAR)
    assert not recommend._version_checked