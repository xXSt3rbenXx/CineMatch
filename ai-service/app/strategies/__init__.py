"""Strategy Registry: nome della modalita' -> classe della strategia.

Per aggiungere una strategia: scrivere la classe (interfaccia Strategy) e aggiungerla qui.
"""
from __future__ import annotations

import numpy as np

from app.catalog import Catalog
from app.strategies.base import Recommendation, Strategy
from app.strategies.quiz import QuizStrategy
from app.strategies.similar import SimilarMovieStrategy

REGISTRY: dict[str, type[Strategy]] = {
    "similar": SimilarMovieStrategy,
    "quiz": QuizStrategy,
}


def build_strategies(catalog: Catalog, tone_scores: dict[str, np.ndarray]) -> dict[str, Strategy]:
    return {name: cls(catalog, tone_scores) for name, cls in REGISTRY.items()}


__all__ = ["REGISTRY", "Recommendation", "Strategy", "build_strategies"]