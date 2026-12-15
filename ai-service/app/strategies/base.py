"""Interfaccia comune delle strategie e funzioni di supporto."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import numpy as np

from app.catalog import Catalog
from app.schemas import RecommendRequest


@dataclass
class Recommendation:
    results: list[tuple[int, float]]  # (movie_id, score), gia' in ordine
    relaxed_filters: list[str] = field(default_factory=list)
    applied: dict | None = None
    exact_count: int | None = None  # solo in "quiz": quanti tra i primi risultati rispettano tutti i filtri


# Alzata quando movie_id non e' nel catalogo; main.py la trasforma in 404 (contratto, §3)
class MovieNotFoundError(Exception):
    def __init__(self, movie_id: int):
        super().__init__(f"Movie {movie_id} is not in the catalog")
        self.movie_id = movie_id


# Alzata da QuizStrategy quando un genere non è nel catalogo; main.py la trasforma in 422 (contratto, §3)
class UnknownGenreError(Exception):
    def __init__(self, unknown: list[tuple[int, str]]):
        super().__init__(", ".join(f"Unknown genre '{genre}'" for _, genre in unknown))
        self.unknown = unknown  # (posizione nella lista genres, nome) di ogni genere sconosciuto


class Strategy(ABC):
    """Una strategia riceve la richiesta e restituisce una lista ordinata di ID con il punteggio."""

    def __init__(self, catalog: Catalog, tone_scores: dict[str, np.ndarray]):
        self.catalog = catalog
        self.tone_scores = tone_scores

    @abstractmethod
    def recommend(self, request: RecommendRequest) -> Recommendation: ...


def excluded_mask(catalog: Catalog, exclude_ids: list[int] | None) -> np.ndarray:
    """True per i film da non restituire. Gli ID sconosciuti vengono ignorati."""
    mask = np.zeros(len(catalog), dtype=bool)
    if not exclude_ids:
        return mask
    for movie_id in exclude_ids:
        index = catalog.id_to_index.get(movie_id)
        if index is not None:
            mask[index] = True
    return mask


def rank(
    catalog: Catalog,
    indices: np.ndarray,
    scores: np.ndarray,
    limit: int,
) -> list[tuple[int, float]]:
    """Ordine deterministico: score decrescente, poi vote_count decrescente, poi id crescente.

    L'ordinamento usa lo score completo; l'arrotondamento a 3 decimali (e lo 0 per i valori
    negativi) si applica solo al valore restituito.
    """
    if indices.size == 0 or limit <= 0:
        return []
    if len(indices) != len(scores):
        raise ValueError(f"Mismatch tra indices ({len(indices)}) e scores ({len(scores)})")

    order = np.lexsort((catalog.ids[indices], -catalog.vote_counts[indices], -scores))[:limit]
    results: list[tuple[int, float]] = []
    for j in order:
        score = float(scores[j])
        results.append((int(catalog.ids[indices[j]]), round(score, 3) if score > 0 else 0.0))
    return results