from __future__ import annotations

from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
import httpx

from app.main import app


def test_feeling_lucky_get_form_renders():
    with TestClient(app) as client:
        response = client.get("/feeling-lucky")

    assert response.status_code == 200
    assert "Feeling Lucky" in response.text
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
    assert "runtime" in response.text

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
        return_value=(None, "Recommendations are currently unavailable. Please try again shortly.")
    )

    with patch("app.routers.recommend._call_ai_service", new=mock_call):
        with TestClient(app) as client:
            response = client.get("/feeling-lucky", params={"tone": "light"})

    assert response.status_code == 200
    assert "Recommendations are currently unavailable" in response.text


def test_similar_degrades_gracefully_on_timeout():
    async def raise_timeout(*args, **kwargs):
        raise httpx.TimeoutException("timeout")

    with patch("httpx.AsyncClient.post", new=raise_timeout):
        with TestClient(app) as client:
            response = client.get("/similar", params={"movie": 550})

    assert response.status_code == 200
    assert "Recommendations are currently unavailable" in response.text