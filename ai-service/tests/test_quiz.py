import pytest

from tests.helpers import FILM_IDS, FILMS, expected_order, ids

FILM = {film[0]: film for film in FILMS}


def quiz(client, **body) -> dict:
    response = client.post("/recommend", json={"mode": "quiz", "tone": "light", **body})
    assert response.status_code == 200
    return response.json()


def exact_ids(data: dict) -> list[int]:
    return ids(data)[:data["exact_count"]]


def loosened_ids(data: dict) -> list[int]:
    return ids(data)[data["exact_count"]:]


# ---------- Senza allentamento (esatti 20 o più, contratto §4 passo 2) ----------

# Senza filtri passano tutti i 30 film: niente allentamento, e limit vale anche sopra 20
def test_no_filters_returns_up_to_limit(client):
    data = quiz(client, limit=100)
    assert sorted(ids(data)) == FILM_IDS
    assert data["relaxed_filters"] == []
    assert data["exact_count"] == len(FILM_IDS)
    assert data["applied"] == {"genres": [], "year_min": None, "year_max": None, "max_runtime": None}


def test_no_relaxation_respects_limit(client):
    data = quiz(client, limit=7)
    assert len(data["results"]) == 7
    assert data["exact_count"] == 7


# Drama o Comedy: 23 film, bastano senza allentare
def test_enough_exact_movies_are_not_relaxed(client):
    data = quiz(client, genres=["Drama", "Comedy"], limit=100)
    assert data["relaxed_filters"] == []
    assert data["applied"]["genres"] == ["Drama", "Comedy"]
    assert len(data["results"]) == data["exact_count"] == 23


# ---------- Filtri ----------

# Generi in OR: passa un film con almeno uno dei generi scelti
def test_genres_are_or(client):
    data = quiz(client, genres=["Western", "Horror"])
    assert sorted(exact_ids(data)) == [101, 102, 103, 104, 105]


# Anni compresi agli estremi: 2000 e 2005 sì, 1999 e 2006 no
def test_years_are_inclusive(client):
    data = quiz(client, year_min=2000, year_max=2005)
    assert sorted(exact_ids(data)) == [106, 107, 127]


def test_only_year_min(client):
    data = quiz(client, year_min=2013)
    assert sorted(exact_ids(data)) == [103, 119, 129, 130]


def test_only_year_max(client):
    data = quiz(client, year_max=1962)
    assert sorted(exact_ids(data)) == [118, 122]


# Durata compresa: 90 minuti sì, 91 no
def test_runtime_is_inclusive(client):
    data = quiz(client, max_runtime=90)
    assert sorted(exact_ids(data)) == [101, 104, 110, 113, 114]


# Con il filtro durata attivo, un film senza durata non passa mai (nemmeno tra gli allentati)
def test_missing_runtime_is_excluded_while_the_filter_is_active(client):
    data = quiz(client, max_runtime=90, limit=100)
    assert data["applied"]["max_runtime"] is not None
    assert 112 not in ids(data)


# Senza filtro durata, il film senza durata è un film come gli altri
def test_missing_runtime_is_kept_without_the_filter(client):
    assert 112 in ids(quiz(client, limit=100))


# ---------- Ordine per tono (§4) ----------

def test_order_is_tone_then_votes_then_id(client, catalog, tone_scores):
    for tone in ("light", "tense", "scary", "thought_provoking", "epic"):
        data = quiz(client, tone=tone, limit=100)
        assert ids(data) == expected_order(catalog, tone_scores[tone], FILM_IDS)


# 115, 116 e 117 hanno lo stesso score: prima 117 (più voti), poi 115 e 116 (id più basso)
def test_ties_go_to_more_votes_then_lower_id(client):
    result = ids(quiz(client, limit=100))
    start = result.index(117)
    assert result[start:start + 3] == [117, 115, 116]


# Lo score è la somiglianza con il tono: arrotondato a 3 decimali e mai negativo
def test_scores_are_tone_similarity(client, catalog, tone_scores):
    for item in quiz(client, tone="tense", limit=100)["results"]:
        score = float(tone_scores["tense"][catalog.id_to_index[item["movie_id"]]])
        assert item["score"] == (round(score, 3) if score > 0 else 0.0)
    # 121 ha "tense" negativo
    assert quiz(client, tone="tense", limit=100)["results"][-1] == {"movie_id": 121, "score": 0.0}


def test_same_request_same_answer(client):
    body = {"tone": "scary", "genres": ["Horror"], "year_min": 2010, "year_max": 2012, "max_runtime": 90}
    assert quiz(client, **body) == quiz(client, **body)


# ---------- Allentamento (§4 passi 3 e 4) ----------

# Solo la durata: 60 -> 90 -> 120 minuti, a 120 i candidati sono 23
def test_runtime_is_relaxed_by_30_minutes(client):
    data = quiz(client, max_runtime=60)
    assert data["relaxed_filters"] == ["runtime"]
    assert data["applied"]["max_runtime"] == 120
    assert data["exact_count"] == 2
    assert sorted(exact_ids(data)) == [113, 114]


# Oltre il film più lungo (180 minuti) il filtro durata si toglie; poi si tolgono i generi
def test_runtime_is_removed_past_the_longest_movie(client):
    data = quiz(client, genres=["Horror"], max_runtime=60)
    assert data["relaxed_filters"] == ["runtime", "genres"]
    assert data["applied"] == {"genres": [], "year_min": None, "year_max": None, "max_runtime": None}
    assert data["exact_count"] == 0


# Solo gli anni: 1955-1960 -> 1945 è prima del primo anno del catalogo (1950), quindi year_min si
# toglie, e year_max continua ad allargarsi di 10 in 10 fino a 2010, dove i candidati sono 24
def test_years_stop_at_the_catalog_edge_and_the_other_limit_keeps_widening(client):
    data = quiz(client, year_min=1955, year_max=1960)
    assert data["relaxed_filters"] == ["years"]
    assert data["applied"]["year_min"] is None
    assert data["applied"]["year_max"] == 2010
    assert data["exact_count"] == 0


# Tutti i filtri, nell'ordine del contratto: durata, anni, generi
def test_relax_order_is_runtime_years_genres(client):
    data = quiz(client, genres=["Horror"], year_min=2010, year_max=2012, max_runtime=90)
    assert data["relaxed_filters"] == ["runtime", "years", "genres"]
    assert data["applied"] == {"genres": [], "year_min": None, "year_max": None, "max_runtime": None}
    assert exact_ids(data) == [104]


# Combinazione impossibile: il risultato non è mai vuoto, resta il catalogo ordinato per tono
def test_result_is_never_empty(client):
    data = quiz(client, genres=["Western"], year_min=1950, year_max=1950, max_runtime=10)
    assert data["exact_count"] == 0
    assert len(data["results"]) == 20


# ---------- Esatti e allentati ----------

# Gli esatti vengono sempre prima, anche se un allentato ha uno score più alto:
# 104 ha score 0 per "light", ma è l'unico esatto
def test_exact_movies_come_first_even_with_lower_scores(client):
    data = quiz(client, genres=["Horror"], year_min=2010, year_max=2012, max_runtime=90)
    scores = [item["score"] for item in data["results"]]
    assert ids(data)[0] == 104
    assert scores[1] > scores[0]


# Ogni gruppo è ordinato per conto suo, e nessun esatto finisce tra gli allentati
def test_each_group_is_sorted_and_groups_never_mix(client, catalog, tone_scores):
    data = quiz(client, max_runtime=90)
    exact = exact_ids(data)
    loosened = loosened_ids(data)
    assert exact == expected_order(catalog, tone_scores["light"], [101, 104, 110, 113, 114])
    assert loosened == expected_order(catalog, tone_scores["light"], loosened)
    assert all(FILM[movie_id][3] > 90 for movie_id in loosened)


# Con l'allentamento al massimo 20 film, anche se limit è più alto
def test_relaxed_answer_has_at_most_20_movies(client):
    data = quiz(client, max_runtime=60, limit=100)
    assert data["relaxed_filters"]
    assert len(data["results"]) == 20


# ...o limit, se è più piccolo: prima gli esatti
@pytest.mark.parametrize("limit, expected_exact", [(1, 1), (2, 2), (5, 2)])
def test_relaxed_answer_respects_a_smaller_limit(client, limit, expected_exact):
    data = quiz(client, max_runtime=60, limit=limit)
    assert len(data["results"]) == limit
    assert data["exact_count"] == expected_exact


# ---------- exclude_ids (§4, regole comuni) ----------

def test_exclude_ids_are_never_returned(client):
    data = quiz(client, genres=["Western"], exclude_ids=[101, 102, 999], limit=100)
    assert not {101, 102} & set(ids(data))
    assert exact_ids(data) == [103]


# Gli esclusi si tolgono prima di contare: con 15 film esclusi restano 15 candidati,
# non c'è niente da allentare e la risposta li contiene tutti
def test_exclude_ids_are_removed_before_counting(client):
    excluded = FILM_IDS[:15]
    data = quiz(client, exclude_ids=excluded, limit=100)
    assert sorted(ids(data)) == FILM_IDS[15:]
    assert data["relaxed_filters"] == []
    assert data["exact_count"] == 15


# Escludere degli esatti può far scattare l'allentamento: Drama o Comedy sono 23,
# togliendone 4 restano 19 esatti
def test_excluding_exact_movies_can_trigger_relaxation(client):
    data = quiz(client, genres=["Drama", "Comedy"], exclude_ids=[106, 107, 108, 109], limit=100)
    assert data["relaxed_filters"] == ["genres"]
    assert data["exact_count"] == 19
    assert not {106, 107, 108, 109} & set(ids(data))
