"""Modalita' "What do you like?": film simili a quello scelto."""
from __future__ import annotations

import numpy as np

from app.schemas import RecommendRequest
from app.strategies.base import MovieNotFoundError, Recommendation, Strategy, excluded_mask, rank


class SimilarMovieStrategy(Strategy):
    def recommend(self, request: RecommendRequest) -> Recommendation:
        catalog = self.catalog
        chosen = catalog.id_to_index.get(request.movie_id)
        if chosen is None:
            raise MovieNotFoundError(request.movie_id)
        scores = catalog.embeddings @ catalog.embeddings[chosen] #Da Giovanni a Giuseppe: vedi la lezione di information retrieval sul vector space model, i vettori sono normalizzati perciò si tratta di cosine similarity

        keep = ~excluded_mask(catalog, request.exclude_ids)
        keep[chosen] = False                 # il film scelto non compare mai
        return Recommendation(results=rank(catalog, np.flatnonzero(keep), scores[np.flatnonzero(keep)], request.limit))
