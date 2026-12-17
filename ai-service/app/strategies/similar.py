"""Modalita' "What do you like?": film simili a quello scelto."""
from __future__ import annotations

import numpy as np

from app.catalog import Catalog
from app.schemas import RecommendRequest
from app.strategies.base import MovieNotFoundError, Recommendation, Strategy, excluded_mask, rank

# Numeri scelti misurando su tutto il catalogo con scripts/check_similar.py
POOL = 100          # film più simili per descrizione che si riordinano con generi e voto
GENRES_MAX = 0.30   # peso massimo dei generi in comune, per i film con generi rari
RARE_SHARE = 0.05   # un genere che ha questa quota di film del catalogo o meno è "raro" e pesa al massimo
QUALITY = 0.10      # peso del voto: decide in pratica tra film quasi ugualmente simili
MIN_VOTES = 50      # voti sotto i quali il voto si avvicina alla media del catalogo (come MIN_VOTES del Core)


# Matrice film × generi: True se il film ha quel genere (colonne nell'ordine di catalog.genres)
def genre_matrix(catalog: Catalog) -> np.ndarray:
    return np.column_stack([catalog.genre_masks[g] for g in catalog.genres])


# Peso dei generi per ogni film scelto, da 0 a GENRES_MAX. Rarità di un genere = log(film del catalogo /
# film con quel genere): un Western dice molto del film, un Drama poco. Il peso cresce con la rarità media
# dei generi del film ed è al massimo quando arriva a quella di un genere con RARE_SHARE dei film
def genre_weights(genres: np.ndarray) -> np.ndarray:
    rarity = np.log(len(genres) / genres.sum(axis=0))
    counts = genres.sum(axis=1)
    mean_rarity = np.divide((genres * rarity).sum(axis=1), counts, out=np.zeros(len(genres)), where=counts > 0)
    return GENRES_MAX * np.minimum(1.0, mean_rarity / np.log(1 / RARE_SHARE))


# Generi in comune tra il film scelto e i candidati (indice di Jaccard): in comune / in tutto, da 0 a 1.
# I generi sono sull'ultimo asse, quindi vale per un film contro molti e per molti film insieme
def genre_overlap(chosen: np.ndarray, candidates: np.ndarray) -> np.ndarray:
    common = (chosen & candidates).sum(axis=-1)
    union = (chosen | candidates).sum(axis=-1)
    return np.divide(common, union, out=np.zeros(common.shape), where=union > 0)


# Voto corretto alla IMDb: (voti × voto + MIN_VOTES × media) / (voti + MIN_VOTES), con la media del
# catalogo pesata sui voti. Con pochi voti si avvicina alla media, così tre voti entusiasti non bastano
def corrected_votes(catalog: Catalog) -> np.ndarray:
    votes = catalog.vote_counts.astype(np.float64)
    ratings = catalog.vote_averages
    mean = np.average(ratings, weights=votes) if votes.sum() > 0 else ratings.mean()
    return (votes * ratings + MIN_VOTES * mean) / (votes + MIN_VOTES)


# Voto corretto riportato da 0 (il peggiore del catalogo) a 1 (il migliore)
def vote_quality(catalog: Catalog) -> np.ndarray:
    corrected = corrected_votes(catalog)
    spread = corrected.max() - corrected.min()
    return (corrected - corrected.min()) / spread if spread > 0 else np.zeros(len(corrected))


# Punteggio finale: (1 - g - QUALITY) × cosine + g × generi in comune + QUALITY × voto (0-1)
def similar_score(cosine: np.ndarray, overlap: np.ndarray, weight: float | np.ndarray, quality: np.ndarray) -> np.ndarray:
    return (1 - weight - QUALITY) * cosine + weight * overlap + QUALITY * quality


class SimilarMovieStrategy(Strategy):
    # Generi, pesi e voti non cambiano finché il servizio è acceso: si calcolano una volta all'avvio
    def __init__(self, catalog: Catalog, tone_scores: dict[str, np.ndarray]):
        super().__init__(catalog, tone_scores)
        self.genres = genre_matrix(catalog)
        self.genre_weights = genre_weights(self.genres)
        self.quality = vote_quality(catalog)

    def recommend(self, request: RecommendRequest) -> Recommendation:
        catalog = self.catalog
        chosen = catalog.id_to_index.get(request.movie_id)
        if chosen is None:
            raise MovieNotFoundError(request.movie_id)
        # Gli embedding sono normalizzati, quindi il prodotto scalare è la cosine similarity
        cosine = catalog.embeddings @ catalog.embeddings[chosen]

        # 1) I POOL film più simili per descrizione, tolti il film scelto e gli exclude_ids.
        # A parità di somiglianza prima i più votati, poi l'id più basso: la scelta è sempre la stessa
        keep = ~excluded_mask(catalog, request.exclude_ids)
        keep[chosen] = False
        candidates = np.flatnonzero(keep)
        order = np.lexsort((catalog.ids[candidates], -catalog.vote_counts[candidates], -cosine[candidates]))
        pool = candidates[order[:POOL]]

        # 2) Riordino del gruppo con i generi in comune e il voto
        overlap = genre_overlap(self.genres[chosen], self.genres[pool])
        scores = similar_score(cosine[pool], overlap, self.genre_weights[chosen], self.quality[pool])
        return Recommendation(results=rank(catalog, pool, scores, request.limit))