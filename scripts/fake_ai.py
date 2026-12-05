# Finto AI Service, per vedere le pagine dei consigli senza il modello (docs/ai-contract.md, §7).
# Stesso formato di GET /health e POST /recommend del contratto, ma niente embeddings:
#   - similar: prima i film con più generi in comune con quello scelto, poi i più votati;
#   - quiz: filtri e allentamento veri (durata, anni, generi, come nel contratto),
#     ma ordinati per voti al posto del tono.
# Le percentuali sono finte: scendono con la posizione in classifica.
#
# Avvio, dalla cartella principale, con il Python del Core (ha già FastAPI e pandas):
#   core\.venv\Scripts\python -m uvicorn --app-dir scripts fake_ai:app --port 8001
# Il Core cerca l'AI proprio su http://localhost:8001: basta avviarlo come al solito.

import json
from pathlib import Path
from typing import Literal

import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

CATALOG_DIR = Path(__file__).resolve().parent.parent / "dataset" / "catalog"

# Le chiavi dei toni del contratto (§5): il finto AI le controlla ma non le usa per ordinare
TONES = {
    "light", "tense", "emotional", "romantic", "epic", "mind_bending",
    "scary", "dark", "thought_provoking", "inspiring", "musical", "coming_of_age",
}
MIN_RESULTS = 20   # sotto questa soglia si allentano i filtri
RUNTIME_STEP = 30  # minuti in più a ogni passo
YEAR_STEP = 10     # anni in più per lato a ogni passo

catalog = pd.read_csv(CATALOG_DIR / "catalog.csv", keep_default_na=False)
catalog["genre_set"] = catalog["genres"].str.split("|").map(set)
VERSION = json.loads((CATALOG_DIR / "meta.json").read_text(encoding="utf-8"))["version"]
GENRES = set().union(*catalog["genre_set"])
FIRST_YEAR, LAST_YEAR = int(catalog["year"].min()), int(catalog["year"].max())
LONGEST = int(catalog["runtime"].max())

app = FastAPI(title="CineMatch fake AI")


class RecommendRequest(BaseModel):
    mode: Literal["similar", "quiz"]
    movie_id: int | None = None
    genres: list[str] = Field(default_factory=list)
    year_min: int | None = None
    year_max: int | None = None
    max_runtime: int | None = None
    tone: str | None = None
    exclude_ids: list[int] = Field(default_factory=list)
    limit: int = Field(default=20, ge=1, le=100)


@app.get("/health")
def health():
    return {"status": "ok", "catalog_version": VERSION}


# Lista per la risposta: id e una percentuale finta che scende con la posizione
def as_results(movies: pd.DataFrame) -> list[dict]:
    return [
        {"movie_id": int(movie_id), "score": round(max(0.9 - i * 0.006, 0.2), 3)}
        for i, movie_id in enumerate(movies["id"])
    ]


def by_votes(movies: pd.DataFrame) -> pd.DataFrame:
    return movies.sort_values(["vote_count", "id"], ascending=[False, True])


# I film che rispettano i filtri (generi in OR, anni e durata compresi)
def apply_filters(movies: pd.DataFrame, f: dict) -> pd.DataFrame:
    keep = pd.Series(True, index=movies.index)
    if f["genres"]:
        keep &= movies["genre_set"].map(lambda g: bool(g & set(f["genres"])))
    if f["year_min"] is not None:
        keep &= movies["year"] >= f["year_min"]
    if f["year_max"] is not None:
        keep &= movies["year"] <= f["year_max"]
    if f["max_runtime"] is not None:
        keep &= (movies["runtime"] > 0) & (movies["runtime"] <= f["max_runtime"])
    return movies[keep]


# Allenta un filtro alla volta: durata, poi anni, poi generi. None se non resta niente da allentare
def relax(f: dict) -> str | None:
    if f["max_runtime"] is not None:
        f["max_runtime"] += RUNTIME_STEP
        if f["max_runtime"] > LONGEST:
            f["max_runtime"] = None
        return "runtime"
    if f["year_min"] is not None or f["year_max"] is not None:
        if f["year_min"] is not None:
            f["year_min"] = None if f["year_min"] - YEAR_STEP <= FIRST_YEAR else f["year_min"] - YEAR_STEP
        if f["year_max"] is not None:
            f["year_max"] = None if f["year_max"] + YEAR_STEP >= LAST_YEAR else f["year_max"] + YEAR_STEP
        return "years"
    if f["genres"]:
        f["genres"] = []
        return "genres"
    return None


@app.post("/recommend")
def recommend(request: RecommendRequest):
    available = catalog[~catalog["id"].isin(request.exclude_ids)]

    if request.mode == "similar":
        if request.movie_id is None:
            raise HTTPException(422, "movie_id is required when mode is 'similar'")
        chosen = catalog[catalog["id"] == request.movie_id]
        if chosen.empty:
            raise HTTPException(404, "Movie not found")
        genres = chosen.iloc[0]["genre_set"]
        pool = available[available["id"] != request.movie_id].copy()
        pool["shared"] = pool["genre_set"].map(lambda g: len(g & genres))
        pool = pool.sort_values(["shared", "vote_count", "id"], ascending=[False, False, True])
        return {"results": as_results(pool.head(request.limit)), "relaxed_filters": [],
                "exact_count": None, "applied": None}

    # Quiz: stessi controlli del contratto (422)
    if request.tone not in TONES:
        raise HTTPException(422, f"Unknown tone '{request.tone}'")
    if len(request.genres) > 2 or any(g not in GENRES for g in request.genres):
        raise HTTPException(422, "At most 2 genres, from the catalog")
    if request.year_min is not None and request.year_max is not None and request.year_min > request.year_max:
        raise HTTPException(422, "year_min must not be greater than year_max")

    f = {"genres": list(request.genres), "year_min": request.year_min,
         "year_max": request.year_max, "max_runtime": request.max_runtime}
    exact = by_votes(apply_filters(available, f))
    relaxed: list[str] = []

    if len(exact) >= MIN_RESULTS:
        # Abbastanza film esatti: niente allentamento, vale limit (Load more)
        ordered = exact.head(request.limit)
    else:
        # Pochi film: si allenta finché non si arriva a 20; gli esatti restano davanti, poi gli altri
        candidates = exact
        while len(candidates) < MIN_RESULTS:
            step = relax(f)
            if step is None:
                break
            if step not in relaxed:
                relaxed.append(step)
            candidates = apply_filters(available, f)
        others = by_votes(candidates[~candidates["id"].isin(exact["id"])])
        ordered = pd.concat([exact, others]).head(MIN_RESULTS)

    return {"results": as_results(ordered), "relaxed_filters": relaxed,
            "exact_count": min(len(exact), len(ordered)), "applied": f}
