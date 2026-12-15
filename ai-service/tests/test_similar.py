from tests.helpers import FILM_IDS, expected_order, ids


def similar(client, **body) -> dict:
    response = client.post("/recommend", json={"mode": "similar", **body})
    assert response.status_code == 200
    return response.json()


# Il film scelto non compare mai; con limit 100 compaiono tutti gli altri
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


# L'ordine è la cosine similarity con il film scelto, poi i voti, poi l'id (§4)
def test_order_is_cosine_similarity(client, catalog):
    chosen = catalog.id_to_index[118]
    scores = catalog.embeddings @ catalog.embeddings[chosen]
    others = [movie_id for movie_id in FILM_IDS if movie_id != 118]
    assert ids(similar(client, movie_id=118, limit=100)) == expected_order(catalog, scores, others)


# 115, 116 e 117 hanno lo stesso embedding: prima 117 (più voti), poi 115 e 116 (id più basso)
def test_ties_go_to_more_votes_then_lower_id(client):
    result = ids(similar(client, movie_id=118, limit=100))
    start = result.index(117)
    assert result[start:start + 3] == [117, 115, 116]


# Score arrotondato a 3 decimali, mai negativo, in ordine decrescente
def test_scores_are_rounded_and_never_negative(client):
    results = similar(client, movie_id=101, limit=100)["results"]
    scores = [item["score"] for item in results]
    assert all(score == round(score, 3) and score >= 0 for score in scores)
    assert scores == sorted(scores, reverse=True)
    # 121 è l'opposto di 101: somiglianza negativa, quindi 0 e in fondo
    assert results[-1] == {"movie_id": 121, "score": 0.0}


# Un film identico a quello scelto ha somiglianza 1
def test_identical_movie_has_score_one(client):
    results = similar(client, movie_id=115, limit=2)["results"]
    assert {item["movie_id"]: item["score"] for item in results} == {117: 1.0, 116: 1.0}


def test_same_request_same_answer(client):
    assert similar(client, movie_id=104, limit=100) == similar(client, movie_id=104, limit=100)
