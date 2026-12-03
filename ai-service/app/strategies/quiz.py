"""Modalita' "Feeling lucky": filtri sui metadati, ordine per tono, allentamento dei filtri."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from app.schemas import RecommendRequest
from app.strategies.base import Recommendation, Strategy, excluded_mask, rank

MIN_CANDIDATES = 20  # soglia fissa: non dipende da `limit`
RUNTIME_STEP = 30    # minuti
YEAR_STEP = 10       # anni per lato


@dataclass
class Filters:
    genres: list[str]
    year_min: int | None
    year_max: int | None
    max_runtime: int | None

    def as_dict(self) -> dict:
        return {
            "genres": list(self.genres),
            "year_min": self.year_min,
            "year_max": self.year_max,
            "max_runtime": self.max_runtime,
        }


class QuizStrategy(Strategy):
    def recommend(self, request: RecommendRequest) -> Recommendation:
        catalog = self.catalog
        available = ~excluded_mask(catalog, request.exclude_ids)
        filters = Filters(
            genres=list(request.genres or []),
            year_min=request.year_min,
            year_max=request.year_max,
            max_runtime=request.max_runtime,
        )

        relaxed: list[str] = []
        candidates = self._candidates(filters, available)

        while candidates.size < MIN_CANDIDATES:
            step = self._relax_one_step(filters)
            if step is None:
                break
            if step not in relaxed:
                relaxed.append(step)
            candidates = self._candidates(filters, available)

        scores = self._tone_scores_for(request.tone, candidates)
        return Recommendation(
            results=rank(catalog, candidates, scores, request.limit),
            relaxed_filters=relaxed,
            applied=filters.as_dict(),
        )

    def _tone_scores_for(self, tone: str | None, candidates: np.ndarray) -> np.ndarray:
        if candidates.size == 0:
            return np.array([], dtype=np.float32)
        if tone and tone in self.tone_scores:
            return self.tone_scores[tone][candidates]
        # Fallback neutro se il tono non e' specificato o non mappato
        return np.zeros(candidates.size, dtype=np.float32)

    # ------------------------------------------------------------------ filtri
    def _candidates(self, f: Filters, available: np.ndarray) -> np.ndarray:
        catalog = self.catalog
        mask = available.copy()

        valid_genres = [g for g in f.genres if g in catalog.genre_masks]
        if valid_genres:
            any_genre = np.zeros(len(catalog), dtype=bool)
            for genre in valid_genres:
                any_genre |= catalog.genre_masks[genre]
            mask &= any_genre

        if f.year_min is not None:
            mask &= catalog.years >= f.year_min
        if f.year_max is not None:
            mask &= catalog.years <= f.year_max
        if f.max_runtime is not None:
            # Film senza durata nota (<= 0) vengono esclusi finche' il filtro durata e' attivo
            mask &= (catalog.runtimes > 0) & (catalog.runtimes <= f.max_runtime)

        return np.flatnonzero(mask)

    # ------------------------------------------------------------- allentamento
    def _relax_one_step(self, f: Filters) -> str | None:
        """Allenta un filtro alla volta: durata, poi anni, poi generi. None se non resta nulla."""
        catalog = self.catalog

        if f.max_runtime is not None:
            f.max_runtime += RUNTIME_STEP
            if f.max_runtime > catalog.max_runtime:
                f.max_runtime = None
            return "runtime"

        if f.year_min is not None or f.year_max is not None:
            if f.year_min is not None:
                f.year_min -= YEAR_STEP
                if f.year_min <= catalog.min_year:
                    f.year_min = None
            if f.year_max is not None:
                f.year_max += YEAR_STEP
                if f.year_max >= catalog.max_year:
                    f.year_max = None
            return "years"

        if f.genres:
            f.genres = []
            return "genres"

        return None