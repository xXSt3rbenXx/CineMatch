# Registry delle strategie (docs/ai-contract.md, §7): l'unico punto che conosce per nome
# le strategie concrete. Le chiavi sono i valori ammessi per "mode" nella richiesta.
from __future__ import annotations

import numpy as np

from app.catalog import Catalog
from app.strategies.base import Strategy
from app.strategies.quiz import QuizStrategy
from app.strategies.similar import SimilarMovieStrategy

REGISTRY: dict[str, type[Strategy]] = {
    "similar": SimilarMovieStrategy,
    "quiz": QuizStrategy,
}


# Crea un'istanza per ogni strategia del REGISTRY; main.py la chiama una volta all'avvio
def build_strategies(catalog: Catalog, tone_scores: dict[str, np.ndarray]) -> dict[str, Strategy]:
    return {mode: cls(catalog, tone_scores) for mode, cls in REGISTRY.items()}
