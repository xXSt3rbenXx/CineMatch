from fastapi.testclient import TestClient

from app.main import create_app
from app.strategies import REGISTRY, build_strategies
from app.strategies.base import Recommendation, Strategy
from app.strategies.quiz import QuizStrategy
from app.strategies.similar import SimilarMovieStrategy
from tests.helpers import fake_encoder


# I nomi del diagramma consegnato (contratto, §7): le chiavi sono i valori ammessi per "mode"
def test_registry_has_the_two_strategies():
    assert REGISTRY == {"similar": SimilarMovieStrategy, "quiz": QuizStrategy}


def test_build_strategies_creates_one_instance_per_mode(catalog, tone_scores):
    strategies = build_strategies(catalog, tone_scores)
    assert set(strategies) == {"similar", "quiz"}
    assert isinstance(strategies["similar"], SimilarMovieStrategy)
    assert isinstance(strategies["quiz"], QuizStrategy)
    for strategy in strategies.values():
        assert strategy.catalog is catalog
        assert strategy.tone_scores is tone_scores


# Strategia finta: restituisce sempre lo stesso film
class EchoStrategy(Strategy):
    def recommend(self, request):
        return Recommendation(results=[(101, 1.0)])


# Aggiungere una strategia = una classe e una riga nel REGISTRY: "mode" la accetta da solo,
# l'endpoint non cambia e le regole del quiz (es. tone obbligatorio) non le si applicano
def test_new_strategy_needs_only_a_registry_entry(catalog_dir, monkeypatch):
    monkeypatch.setitem(REGISTRY, "echo", EchoStrategy)
    with TestClient(create_app(catalog_dir=catalog_dir, encoder=fake_encoder)) as client:
        response = client.post("/recommend", json={"mode": "echo"})
    assert response.status_code == 200
    assert response.json()["results"] == [{"movie_id": 101, "score": 1.0}]
