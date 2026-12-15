import numpy as np
import pytest

from app.tones import TONE_PHRASES, compute_tone_scores, encode_tones, tone_report
from tests.helpers import FILM_IDS, expected_order, fake_encoder

# Le chiavi del §5 del contratto: il Core le usa nel form, non possono cambiare
CONTRACT_TONES = {
    "light", "tense", "emotional", "romantic", "epic", "mind_bending",
    "scary", "dark", "thought_provoking", "inspiring", "musical", "coming_of_age",
}


def test_tones_are_the_contract_keys():
    assert set(TONE_PHRASES) == CONTRACT_TONES


def test_every_tone_has_at_least_one_phrase():
    for phrases in TONE_PHRASES.values():
        assert phrases and all(isinstance(phrase, str) and phrase.strip() for phrase in phrases)


# ---------- encode_tones ----------

def test_one_unit_vector_per_tone():
    vectors = encode_tones(fake_encoder)
    assert set(vectors) == CONTRACT_TONES
    for vector in vectors.values():
        assert np.isclose(np.linalg.norm(vector), 1.0)
    assert np.allclose(vectors["light"], [1, 0, 0, 0])


# Con due frasi il tono è la media dei due vettori, normalizzata (§5)
def test_two_phrases_are_averaged():
    half = 1 / np.sqrt(2)
    assert np.allclose(encode_tones(fake_encoder)["thought_provoking"], [half, half, 0, 0])


def test_tone_without_phrases_is_an_error(monkeypatch):
    monkeypatch.setitem(TONE_PHRASES, "light", [])
    with pytest.raises(ValueError, match="light"):
        encode_tones(fake_encoder)


# ---------- compute_tone_scores ----------

# Lo score di un film per un tono è la cosine similarity: con il codificatore finto,
# per "light" è la prima coordinata dell'embedding, per "tense" la seconda
def test_tone_scores_are_cosine_similarity(catalog):
    scores = compute_tone_scores(catalog, encode_tones(fake_encoder))
    assert set(scores) == CONTRACT_TONES
    assert np.allclose(scores["light"], catalog.embeddings[:, 0])
    assert np.allclose(scores["tense"], catalog.embeddings[:, 1])
    assert all(len(values) == len(catalog) for values in scores.values())


# Un modello diverso da quello del catalogo dà vettori di un'altra dimensione: errore chiaro all'avvio
def test_wrong_model_is_an_error(catalog):
    with pytest.raises(ValueError, match="modello"):
        compute_tone_scores(catalog, {"light": np.ones(3, dtype=np.float32)})


# ---------- tone_report (verifica delle frasi, §5) ----------

def test_tone_report_lists_the_top_movies(catalog):
    report = tone_report(catalog, fake_encoder, top=5)
    scores = compute_tone_scores(catalog, encode_tones(fake_encoder))
    for tone, movies in report["top"].items():
        assert [movie["id"] for movie in movies] == expected_order(catalog, scores[tone], FILM_IDS)[:5]
        assert set(movies[0]) == {"id", "title", "year", "genres", "score"}


def test_tone_report_flags_tones_too_close(catalog):
    report = tone_report(catalog, fake_encoder)
    pairs = {(a, b): value for a, b, value in report["pairs"]}
    # Una coppia per ogni due toni, dalla più vicina alla più lontana
    assert len(pairs) == len(CONTRACT_TONES) * (len(CONTRACT_TONES) - 1) // 2
    values = [value for _, _, value in report["pairs"]]
    assert values == sorted(values, reverse=True)
    # light e tense stanno su assi diversi; emotional e romantic sullo stesso
    assert pairs[("light", "tense")] == 0.0
    assert pairs[("emotional", "romantic")] == 1.0
    assert ("emotional", "romantic", 1.0) in report["too_close"]
    # light e thought_provoking: 0.707, sotto la soglia di 0.8
    assert pairs[("light", "thought_provoking")] == 0.707
    assert all(value > 0.8 for _, _, value in report["too_close"])
