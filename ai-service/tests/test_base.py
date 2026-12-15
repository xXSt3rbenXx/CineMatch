import numpy as np
import pytest

from app.strategies.base import MovieNotFoundError, UnknownGenreError, excluded_mask, rank


def _indices(catalog, movie_ids):
    return np.array([catalog.id_to_index[movie_id] for movie_id in movie_ids])


# ---------- rank ----------

# 115, 116 e 117 con lo stesso score: 117 ha più voti, tra 115 e 116 (stessi voti) vince l'id più basso
def test_rank_orders_by_score_then_votes_then_id(catalog):
    indices = _indices(catalog, [116, 115, 117, 101])
    scores = np.array([0.5, 0.5, 0.5, 0.9], dtype=np.float32)
    assert [movie_id for movie_id, _ in rank(catalog, indices, scores, 10)] == [101, 117, 115, 116]


# L'ordine usa lo score completo, l'arrotondamento si fa solo sul valore restituito:
# 107 (0.12345) resta davanti a 106 (0.12344) anche se tutti e due diventano 0.123
def test_rank_rounds_only_the_returned_score(catalog):
    indices = _indices(catalog, [106, 107])
    scores = np.array([0.12344, 0.12345], dtype=np.float32)
    assert rank(catalog, indices, scores, 10) == [(107, 0.123), (106, 0.123)]


def test_rank_turns_negative_scores_into_zero(catalog):
    indices = _indices(catalog, [101, 102])
    scores = np.array([-0.4, 0.0], dtype=np.float32)
    assert rank(catalog, indices, scores, 10) == [(102, 0.0), (101, 0.0)]


def test_rank_keeps_the_first_limit(catalog):
    indices = _indices(catalog, [101, 102, 103])
    scores = np.array([0.1, 0.3, 0.2], dtype=np.float32)
    assert rank(catalog, indices, scores, 2) == [(102, 0.3), (103, 0.2)]


def test_rank_with_nothing_to_rank(catalog):
    empty = np.array([], dtype=np.int64)
    assert rank(catalog, empty, np.array([], dtype=np.float32), 10) == []
    assert rank(catalog, _indices(catalog, [101]), np.array([0.5], dtype=np.float32), 0) == []


def test_rank_rejects_misaligned_scores(catalog):
    with pytest.raises(ValueError):
        rank(catalog, _indices(catalog, [101, 102]), np.array([0.5], dtype=np.float32), 10)


# ---------- excluded_mask ----------

def test_excluded_mask_marks_only_known_ids(catalog):
    mask = excluded_mask(catalog, [101, 130, 999])
    assert mask.sum() == 2
    assert mask[catalog.id_to_index[101]] and mask[catalog.id_to_index[130]]


def test_excluded_mask_with_no_ids(catalog):
    assert not excluded_mask(catalog, []).any()
    assert not excluded_mask(catalog, None).any()
    assert len(excluded_mask(catalog, None)) == len(catalog)


# ---------- Errori delle strategie ----------

def test_movie_not_found_error():
    error = MovieNotFoundError(999)
    assert error.movie_id == 999
    assert str(error) == "Movie 999 is not in the catalog"


def test_unknown_genre_error():
    error = UnknownGenreError([(0, "Cowboys"), (2, "Aliens")])
    assert error.unknown == [(0, "Cowboys"), (2, "Aliens")]
    assert str(error) == "Unknown genre 'Cowboys', Unknown genre 'Aliens'"
