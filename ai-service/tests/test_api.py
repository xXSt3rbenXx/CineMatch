import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from tests.helpers import MODEL, VERSION, fake_encoder


# ---------- GET /health (contratto, §2) ----------

def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "catalog_version": VERSION}


# ---------- Formato della risposta (contratto, §3) ----------

def _check_results(data):
    assert set(data) == {"results", "relaxed_filters", "exact_count", "applied"}
    for item in data["results"]:
        assert set(item) == {"movie_id", "score"}
        assert isinstance(item["movie_id"], int)
        assert isinstance(item["score"], float)


def test_similar_response_format(client):
    response = client.post("/recommend", json={"mode": "similar", "movie_id": 101})
    assert response.status_code == 200
    data = response.json()
    _check_results(data)
    # In similar niente filtri: relaxed_filters vuoto, exact_count e applied null
    assert data["relaxed_filters"] == []
    assert data["exact_count"] is None
    assert data["applied"] is None


def test_quiz_response_format(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "genres": ["Horror"], "max_runtime": 90})
    assert response.status_code == 200
    data = response.json()
    _check_results(data)
    assert isinstance(data["exact_count"], int)
    assert set(data["applied"]) == {"genres", "year_min", "year_max", "max_runtime"}
    assert set(data["relaxed_filters"]) <= {"runtime", "years", "genres"}


# Senza limit si usa il default del contratto, 20
def test_default_limit_is_20(client):
    data = client.post("/recommend", json={"mode": "similar", "movie_id": 101}).json()
    assert len(data["results"]) == 20


# ---------- Errori (contratto, §3) ----------

def test_unknown_movie_is_404(client):
    response = client.post("/recommend", json={"mode": "similar", "movie_id": 999})
    assert response.status_code == 404
    assert "999" in response.json()["detail"]


@pytest.mark.parametrize("body", [
    {},                                                                            # mode mancante
    {"mode": "random"},                                                            # mode che non è nel REGISTRY
    {"mode": "similar"},                                                           # movie_id mancante
    {"mode": "quiz"},                                                              # tone mancante
    {"mode": "quiz", "tone": "sleepy"},                                            # tono sconosciuto
    {"mode": "quiz", "tone": "light", "genres": ["Western", "Drama", "Comedy"]},    # più di 2 generi
    {"mode": "quiz", "tone": "light", "year_min": 2000, "year_max": 1990},         # anni invertiti
    {"mode": "similar", "movie_id": 101, "limit": 0},                              # limit sotto 1
    {"mode": "similar", "movie_id": 101, "limit": 101},                            # limit sopra 100
    {"mode": "quiz", "tone": "light", "limit": 0},
    {"mode": "quiz", "tone": "light", "limit": 101},
    {"mode": "similar", "movie_id": "abc"},                                        # tipo sbagliato
])
def test_invalid_requests_are_422(client, body):
    assert client.post("/recommend", json=body).status_code == 422


# Il 422 di un genere sconosciuto ha il formato standard di FastAPI e indica quale genere è sbagliato
def test_unknown_genre_is_422_with_its_position(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "genres": ["Western", "Cowboys"]})
    assert response.status_code == 422
    assert response.json()["detail"] == [
        {"type": "value_error", "loc": ["body", "genres", 1], "msg": "Unknown genre 'Cowboys'", "input": "Cowboys"},
    ]


def test_every_unknown_genre_is_reported(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "genres": ["Cowboys", "Aliens"]})
    assert response.status_code == 422
    assert [error["loc"] for error in response.json()["detail"]] == [["body", "genres", 0], ["body", "genres", 1]]


def test_unknown_mode_lists_valid_modes(client):
    response = client.post("/recommend", json={"mode": "random"})
    assert "similar, quiz" in response.json()["detail"][0]["msg"]


def test_unknown_tone_lists_valid_tones(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "sleepy"})
    assert "light, tense" in response.json()["detail"][0]["msg"]


# ---------- Richieste valide ai bordi ----------

@pytest.mark.parametrize("limit", [1, 100])
def test_limit_bounds_are_valid(client, limit):
    response = client.post("/recommend", json={"mode": "similar", "movie_id": 101, "limit": limit})
    assert response.status_code == 200


# Un genere ripetuto conta una volta sola: tre voci ma due generi
def test_repeated_genres_count_once(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "genres": ["Drama", "Drama", "Comedy"]})
    assert response.status_code == 200
    assert response.json()["applied"]["genres"] == ["Drama", "Comedy"]


def test_same_year_min_and_max_is_valid(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "year_min": 2000, "year_max": 2000})
    assert response.status_code == 200


# In similar i campi del quiz si ignorano, anche se non sarebbero validi (§3)
def test_similar_ignores_quiz_fields(client):
    body = {"mode": "similar", "movie_id": 101, "genres": ["Cowboys", "A", "B"], "tone": "sleepy",
            "year_min": 2020, "year_max": 1990, "max_runtime": 10}
    response = client.post("/recommend", json=body)
    assert response.status_code == 200
    assert len(response.json()["results"]) == 20


def test_quiz_ignores_movie_id(client):
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", "movie_id": 999})
    assert response.status_code == 200


# ---------- Avvio del servizio ----------

# Senza catalog_dir il servizio usa CATALOG_DIR (config.py), come in Docker
def test_catalog_comes_from_env(catalog_dir, monkeypatch):
    monkeypatch.setenv("CATALOG_DIR", str(catalog_dir))
    with TestClient(create_app(encoder=fake_encoder)) as client:
        assert client.get("/health").json()["catalog_version"] == VERSION


# Senza encoder si carica il modello scritto in meta.json, lo stesso degli embedding dei film
def test_tone_model_comes_from_meta(catalog_dir, monkeypatch):
    loaded = []

    def fake_loader(model_name):
        loaded.append(model_name)
        return fake_encoder

    monkeypatch.setattr("app.main.load_sentence_encoder", fake_loader)
    with TestClient(create_app(catalog_dir=catalog_dir)) as client:
        assert client.get("/health").status_code == 200
    assert loaded == [MODEL]


# Un catalogo mancante ferma l'avvio con un errore chiaro, invece di partire senza dati
def test_missing_catalog_stops_startup(tmp_path):
    with pytest.raises(FileNotFoundError, match="build_catalog"):
        with TestClient(create_app(catalog_dir=tmp_path, encoder=fake_encoder)):
            pass
