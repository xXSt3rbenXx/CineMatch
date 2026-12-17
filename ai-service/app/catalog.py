"""Caricamento del catalogo statico (catalog.csv + embeddings.npy + meta.json)."""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger("ai-service")

REQUIRED_COLUMNS = ("id", "title", "year", "runtime", "genres", "vote_count", "vote_average")


@dataclass(frozen=True)
class Catalog:
    """Il catalogo in memoria. La riga i di ogni array corrisponde alla riga i di embeddings."""

    version: str
    model: str
    ids: np.ndarray            # int64
    titles: list[str]
    years: np.ndarray          # int64
    runtimes: np.ndarray       # float64, 0 = durata mancante
    vote_counts: np.ndarray    # int64
    vote_averages: np.ndarray  # float64, voto medio di TMDB (0-10), 0 = voto mancante
    genre_strings: list[str]   # generi del film, separati da "|" (come nel CSV)
    genres: list[str]          # generi validi, calcolati dal catalogo
    genre_masks: dict[str, np.ndarray]
    embeddings: np.ndarray     # float32, righe normalizzate
    id_to_index: dict[int, int]
    min_year: int
    max_year: int
    max_runtime: int

    def __len__(self) -> int:
        return len(self.ids)

    @classmethod
    def load(cls, directory: str | Path) -> "Catalog":
        directory = Path(directory)
        for name in ("catalog.csv", "embeddings.npy", "meta.json"):
            if not (directory / name).exists():
                raise FileNotFoundError(
                    f"Manca {directory / name}. Per ottenere il catalogo necessario, esegui: python scripts/build_catalog.py"
                )

        meta = json.loads((directory / "meta.json").read_text(encoding="utf-8"))
        df = pd.read_csv(directory / "catalog.csv")
        missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
        if missing:
            raise ValueError(f"catalog.csv non ha le colonne: {', '.join(missing)}")
        if df.empty:
            raise ValueError("catalog.csv e' vuoto")
        if not df["id"].is_unique:
            raise ValueError("catalog.csv contiene ID duplicati")

        embeddings = np.load(directory / "embeddings.npy")
        if embeddings.ndim != 2 or embeddings.shape[0] != len(df):
            raise ValueError(
                f"embeddings.npy ha forma {embeddings.shape} ma il catalogo ha {len(df)} film: "
                "i due file non sono allineati, rigenera il catalogo"
            )
        embeddings = np.ascontiguousarray(embeddings, dtype=np.float32)
        norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
        if not np.allclose(norms, 1.0, atol=1e-3):
            logger.warning("Gli embedding non sono normalizzati: li normalizzo all'avvio")
            embeddings = embeddings / np.clip(norms, 1e-12, None)

        ids = df["id"].to_numpy(dtype=np.int64)
        years = pd.to_numeric(df["year"], errors="coerce").fillna(0).to_numpy(dtype=np.int64)
        runtimes = pd.to_numeric(df["runtime"], errors="coerce").fillna(0).to_numpy(dtype=np.float64)
        votes = pd.to_numeric(df["vote_count"], errors="coerce").fillna(0).to_numpy(dtype=np.int64)
        averages = pd.to_numeric(df["vote_average"], errors="coerce").fillna(0).to_numpy(dtype=np.float64)
        genre_strings = df["genres"].fillna("").astype(str).tolist()
        genre_lists = [[g for g in s.split("|") if g] for s in genre_strings]
        valid_genres = sorted({g for lst in genre_lists for g in lst})
        masks = {g: np.array([g in lst for lst in genre_lists], dtype=bool) for g in valid_genres}

        known_years = years[years > 0]
        return cls(
            version=str(meta["version"]),
            model=str(meta["model"]),
            ids=ids,
            titles=df["title"].fillna("").astype(str).tolist(),
            years=years,
            runtimes=runtimes,
            vote_counts=votes,
            vote_averages=averages,
            genre_strings=genre_strings,
            genres=valid_genres,
            genre_masks=masks,
            embeddings=embeddings,
            id_to_index={int(i): n for n, i in enumerate(ids)},
            min_year=int(known_years.min()) if known_years.size else 0,
            max_year=int(known_years.max()) if known_years.size else 0,
            max_runtime=int(runtimes.max()),
        )
