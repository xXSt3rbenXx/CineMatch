"""Toni del quiz: chiavi fisse (usate dal Core), frasi scelte e provate qui.

Ogni tono e' l'embedding della sua frase (o la media normalizzata dei vettori, se le frasi
sono piu' di una). Gli embedding dei film sono normalizzati e fissi, quindi lo score di ogni
film per ogni tono si calcola una sola volta all'avvio.
"""
from __future__ import annotations

from typing import Callable, Sequence

import numpy as np

from app.catalog import Catalog

TONE_PHRASES: dict[str, list[str]] = {
    "light": [
        "A group of friends get into hilarious misadventures on a road trip. "
        "Keywords: friendship, best friend, group of friends, road trip, party, holiday."
    ],
    "tense": [
        "A detective races against time to stop a ruthless killer before he strikes again. "
        "Keywords: murder, serial killer, suspense, kidnapping, hostage, race against time."
    ],
    "emotional": [
        "After a tragedy, a man struggles to rebuild his life and find hope again. "
        "Keywords: dying and death, loss of father, loss of mother, loss of family, cancer, "
        "father son relationship."
    ],
    "romantic": [
        "Two strangers fall in love despite everything standing in their way. "
        "Keywords: love, new love, love of one's life, romance, romantic comedy."
    ],
    "epic": [
        "A hero embarks on an epic quest across vast lands to defeat a powerful enemy. "
        "Keywords: battle, army, war, hero, kingdom, sword and sorcery."
    ],
    "mind_bending": [
        "Reality starts to fall apart as a man uncovers a mystery about time and memory. "
        "Keywords: time travel, dream, virtual reality, memory, parallel world, identity."
    ],
    "scary": [
        "A family moves into a house haunted by a terrifying evil presence. "
        "Keywords: ghost, supernatural, demon, haunted house, demonic possession, curse, exorcism."
    ],
    "dark": [
        "A man is drawn into a violent world of gangsters, corruption and revenge. "
        "Keywords: corruption, gangster, revenge, prison, violence, drug dealer, neo-noir."
    ],
    "thought_provoking": [
        "A scientist creates a machine that thinks and feels, and must decide what it means to be human. "
        "Keywords: artificial intelligence, philosophy, identity, clone, afterlife.",
        "An ordinary man discovers that his whole life is a lie and starts to question the world he lives in. "
        "Keywords: philosophy, faith, religion, loneliness, midlife crisis, dystopia.",
    ],
    "inspiring": [
        "An underdog fights against all odds to make his dream come true. "
        "Keywords: sport, underdog, based on true story, biography, competition, teacher."
    ],
    "musical": [
        "A young singer chases her dream of performing on the big stage, one song and one dance at a time. "
        "Keywords: musical, music, singer, dancing, dance, concert."
    ],
    "coming_of_age": [
        "A shy teenager survives high school, first crushes and a summer that changes everything. "
        "Keywords: coming of age, teenager, high school, school, summer."
    ],
}

Encoder = Callable[[Sequence[str]], np.ndarray]


def _normalize_rows(mat: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(mat, axis=-1, keepdims=True)
    return mat / np.maximum(norms, 1e-12)


def load_sentence_encoder(model_name: str) -> Encoder:
    """Codificatore reale (Sentence-Transformers). L'import e' tardivo: e' pesante e nei test non serve."""
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_name)

    def encode(texts: Sequence[str]) -> np.ndarray:
        return model.encode(
            list(texts),
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )

    return encode


def encode_tones(encode: Encoder) -> dict[str, np.ndarray]:
    """Un vettore normalizzato per tono: l'embedding della frase o la media delle frasi."""
    vectors: dict[str, np.ndarray] = {}
    for key, phrases in TONE_PHRASES.items():
        if not phrases:
            raise ValueError(f"Nessuna frase definita per il tono '{key}'")
        embedded = np.asarray(encode(phrases), dtype=np.float32)
        if embedded.ndim == 1:
            embedded = embedded[None, :]
        mean_vec = embedded.mean(axis=0, keepdims=True)
        vectors[key] = _normalize_rows(mean_vec)[0].astype(np.float32)
    return vectors


def compute_tone_scores(catalog: Catalog, tone_vectors: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    """Score (cosine similarity) di ogni film per ogni tono, calcolato una sola volta."""
    scores: dict[str, np.ndarray] = {}
    expected_dim = catalog.embeddings.shape[1]
    for key, vector in tone_vectors.items():
        if vector.shape[0] != expected_dim:
            raise ValueError(
                f"Il tono '{key}' ha dimensione {vector.shape[0]} ma gli embedding del catalogo "
                f"{expected_dim}: il modello non coincide con quello del catalogo"
            )
        scores[key] = (catalog.embeddings @ vector).astype(np.float32)
    return scores


def tone_report(catalog: Catalog, encode: Encoder, top: int = 15, too_close: float = 0.8) -> dict:
    """Per verificare le frasi: i primi film di ogni tono e la similarita' tra i toni."""
    vectors = encode_tones(encode)
    scores = compute_tone_scores(catalog, vectors)
    tops = {}
    for key, s in scores.items():
        order = np.lexsort((catalog.ids, -catalog.vote_counts, -s))[:top]
        tops[key] = [
            {
                "id": int(catalog.ids[i]),
                "title": catalog.titles[i],
                "year": int(catalog.years[i]),
                "genres": catalog.genre_strings[i],
                "score": round(float(s[i]), 3),
            }
            for i in order
        ]
    keys = list(vectors)
    unit = {k: v / max(float(np.linalg.norm(v)), 1e-12) for k, v in vectors.items()}
    pairs = [(a, b, round(float(unit[a] @ unit[b]), 3)) for n, a in enumerate(keys) for b in keys[n + 1 :]]
    pairs.sort(key=lambda p: -p[2])
    return {"top": tops, "pairs": pairs, "too_close": [p for p in pairs if p[2] > too_close]}