import math
from collections import Counter

import numpy as np
import pytest

from app.catalog import Catalog
from app.strategies import similar as similar_module
from app.strategies.similar import GENRES_MAX, corrected_votes, genre_overlap, genre_weights, vote_quality
from tests.helpers import FILM_IDS, FILMS, expected_order, ids, write_catalog


def similar(client, **body) -> dict:
    response = client.post("/recommend", json={"mode": "similar", **body})
    assert response.status_code == 200
    return response.json()


# Score atteso di ogni film, ricalcolato qui a mano con i numeri del contratto (§4), senza usare il servizio:
# (1 - g - 0,10) × cosine + g × generi in comune + 0,10 × voto corretto (0-1)
def expected_scores(catalog, movie_id: int) -> np.ndarray:
    n = len(catalog)
    genres = [set(s.split("|")) for s in catalog.genre_strings]
    films_with = Counter(g for film in genres for g in film)
    chosen = catalog.id_to_index[movie_id]
    rarity = sum(math.log(n / films_with[g]) for g in genres[chosen]) / len(genres[chosen])
    weight = 0.30 * min(1, rarity / math.log(1 / 0.05))
    votes, ratings = catalog.vote_counts, catalog.vote_averages
    mean = sum(v * r for v, r in zip(votes, ratings)) / sum(votes)
    corrected = [(v * r + 50 * mean) / (v + 50) for v, r in zip(votes, ratings)]
    quality = [(c - min(corrected)) / (max(corrected) - min(corrected)) for c in corrected]
    cosine = catalog.embeddings @ catalog.embeddings[chosen]
    return np.array([
        (1 - weight - 0.10) * cosine[i] + weight * len(genres[i] & genres[chosen]) / len(genres[i] | genres[chosen])
        + 0.10 * quality[i]
        for i in range(n)
    ])


# ---------- Film restituiti ----------

# Il film scelto non compare mai; con limit 100 compaiono tutti gli altri (il catalogo ha meno di 100 film)
def test_chosen_movie_is_never_returned(client):
    result = ids(similar(client, movie_id=101, limit=100))
    assert 101 not in result
    assert sorted(result) == [movie_id for movie_id in FILM_IDS if movie_id != 101]


# Gli exclude_ids non compaiono mai; un id che non è nel catalogo si ignora
def test_exclude_ids_are_never_returned(client):
    result = ids(similar(client, movie_id=101, exclude_ids=[102, 103, 999], limit=100))
    assert not {102, 103} & set(result)
    assert len(result) == len(FILM_IDS) - 3


# Escludere il film scelto non cambia niente: è già fuori
def test_excluding_the_chosen_movie_is_harmless(client):
    assert similar(client, movie_id=101, exclude_ids=[101], limit=100) == similar(client, movie_id=101, limit=100)


def test_results_are_at_most_limit(client):
    assert len(similar(client, movie_id=101, limit=5)["results"]) == 5
    assert len(similar(client, movie_id=101, limit=1)["results"]) == 1


# Si riordinano solo i POOL film più simili per descrizione: un film fuori dal gruppo non torna mai,
# nemmeno se con i generi passerebbe davanti. Con un gruppo di 4, per 101 restano 127, 130, 119 e 125;
# 103 (Western come 101) resta fuori, anche se con tutto il catalogo sarebbe il primo (test sotto)
def test_movies_outside_the_pool_are_never_returned(client, monkeypatch):
    monkeypatch.setattr(similar_module, "POOL", 4)
    assert sorted(ids(similar(client, movie_id=101, limit=100))) == [119, 125, 127, 130]


# Gli exclude_ids si tolgono prima di scegliere il gruppo: escluso 127, entra il quinto più simile (117)
def test_exclude_ids_are_removed_before_the_pool(client, monkeypatch):
    monkeypatch.setattr(similar_module, "POOL", 4)
    assert sorted(ids(similar(client, movie_id=101, exclude_ids=[127], limit=100))) == [117, 119, 125, 130]


# La scelta del gruppo è sempre la stessa: 115, 116 e 117 sono ugualmente simili a 118; con un gruppo
# di 2 entrano 117 (più voti) e 115 (id più basso), mai 116
def test_pool_ties_go_to_more_votes_then_lower_id(client, monkeypatch):
    monkeypatch.setattr(similar_module, "POOL", 2)
    assert ids(similar(client, movie_id=118, limit=100)) == [117, 115]


# ---------- Ordine e score ----------

# L'ordine è lo score di similar, poi i voti, poi l'id (§4)
def test_order_is_the_similar_score(client, catalog):
    for movie_id in (101, 104, 118):
        others = [other for other in FILM_IDS if other != movie_id]
        expected = expected_order(catalog, expected_scores(catalog, movie_id), others)
        assert ids(similar(client, movie_id=movie_id, limit=100)) == expected


# Lo score restituito è quello della formula, arrotondato a 3 decimali
def test_scores_follow_the_formula(client, catalog):
    scores = expected_scores(catalog, 104)
    for item in similar(client, movie_id=104, limit=100)["results"]:
        expected = scores[catalog.id_to_index[item["movie_id"]]]
        assert item["score"] == round(max(expected, 0), 3)


# I generi in comune fanno salire un film: per 101 (solo Western, genere raro) 103 è solo il nono per
# descrizione, ma ha in comune il Western e un buon voto, e passa primo
def test_shared_genres_move_a_movie_up(client, catalog):
    cosine = catalog.embeddings @ catalog.embeddings[catalog.id_to_index[101]]
    by_description = expected_order(catalog, cosine, [other for other in FILM_IDS if other != 101])
    assert by_description.index(103) == 8
    assert ids(similar(client, movie_id=101, limit=1)) == [103]


# 115, 116 e 117 hanno lo stesso embedding, gli stessi generi e lo stesso voto: prima 117, che con più voti
# ha il voto corretto più alto (7,0 è sopra la media), poi 115 e 116, identici in tutto (id più basso)
def test_twins_more_votes_first_then_lower_id(client):
    result = ids(similar(client, movie_id=118, limit=100))
    start = result.index(117)
    assert result[start:start + 3] == [117, 115, 116]


# Un film identico per descrizione e generi ha score 1 - 0,10 × (1 - voto): arriva a 1 solo con il voto
# più alto del catalogo
def test_identical_movie_score_depends_only_on_the_vote(client, catalog):
    quality = vote_quality(catalog)
    scores = {item["movie_id"]: item["score"] for item in similar(client, movie_id=115, limit=100)["results"]}
    for twin in (116, 117):
        assert scores[twin] == round(1 - 0.10 * (1 - quality[catalog.id_to_index[twin]]), 3)
        assert scores[twin] < 1


# Score arrotondato a 3 decimali, tra 0 e 1, in ordine decrescente
def test_scores_are_rounded_and_between_zero_and_one(client):
    results = similar(client, movie_id=101, limit=100)["results"]
    scores = [item["score"] for item in results]
    assert all(score == round(score, 3) and 0 <= score <= 1 for score in scores)
    assert scores == sorted(scores, reverse=True)
    # 121 è l'opposto di 101 (cosine -1), non ha generi in comune e ha il voto più basso: score negativo,
    # quindi 0 e in fondo
    assert results[-1] == {"movie_id": 121, "score": 0.0}


def test_same_request_same_answer(client):
    assert similar(client, movie_id=104, limit=100) == similar(client, movie_id=104, limit=100)


# ---------- Pezzi della formula ----------

# I generi rari pesano di più, fino a GENRES_MAX. 40 film: B è solo nel film 0 (2,5%, sotto il 5%:
# peso massimo), C nei film 1-4 (10%), A in quasi tutti; il film 39 non ha generi (peso 0)
def test_rare_genres_weigh_more():
    genres = np.zeros((40, 3), dtype=bool)     # colonne: A, B, C
    genres[0, 1] = True
    genres[1:5, 2] = True
    genres[5:39, 0] = True
    weights = genre_weights(genres)
    assert weights[0] == GENRES_MAX
    assert weights[1] == pytest.approx(GENRES_MAX * math.log(10) / math.log(20))
    assert GENRES_MAX > weights[1] > weights[5] > weights[39] == 0


# Generi in comune: in comune / in tutto; due film senza generi non danno errore
def test_genre_overlap():
    western, western_action, comedy, none = [False, True, False], [True, True, False], [False, False, True], [False] * 3
    chosen = np.array(western)
    candidates = np.array([western, western_action, comedy, none])
    assert list(genre_overlap(chosen, candidates)) == [1.0, 0.5, 0.0, 0.0]
    assert list(genre_overlap(np.array(none), np.array([none]))) == [0.0]


# Voto corretto alla IMDb: senza voti è la media del catalogo (pesata sui voti); tre voti da 10 non
# bastano a superare un film con 800 voti e 7,1
def test_corrected_vote_with_few_votes(tmp_path):
    films = FILMS[:3] + [
        (998, "No Votes", 2000, 90, "Drama", 0, 10.0, (1, 0, 0, 0)),
        (999, "Three Fans", 2000, 90, "Drama", 3, 10.0, (1, 0, 0, 0)),
    ]
    catalog = Catalog.load(write_catalog(tmp_path, films))
    corrected = corrected_votes(catalog)
    mean = (500 * 6.8 + 300 * 6.2 + 800 * 7.1 + 3 * 10.0) / (500 + 300 + 800 + 3)
    assert corrected[catalog.id_to_index[998]] == pytest.approx(mean)
    assert mean < corrected[catalog.id_to_index[999]] < corrected[catalog.id_to_index[103]]


# Voto riportato da 0 (il peggiore del catalogo, 121) a 1 (il migliore)
def test_vote_quality_goes_from_zero_to_one(catalog):
    quality = vote_quality(catalog)
    assert quality.min() == 0 and quality.max() == 1
    assert quality[catalog.id_to_index[121]] == 0