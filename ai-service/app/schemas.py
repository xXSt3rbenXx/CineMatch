"""Contratto di POST /recommend (vedi docs/ai-contract.md)."""
from __future__ import annotations

from pydantic import BaseModel, Field, field_validator, model_validator

from app.tones import TONE_PHRASES

MAX_GENRES = 2


class RecommendRequest(BaseModel):
    mode: str  # una delle chiavi del REGISTRY (app/strategies/__init__.py)
    movie_id: int | None = None
    genres: list[str] = Field(default_factory=list)
    year_min: int | None = None
    year_max: int | None = None
    max_runtime: int | None = None
    tone: str | None = None
    exclude_ids: list[int] = Field(default_factory=list)
    limit: int = Field(default=20, ge=1, le=100)

    @field_validator("mode")
    @classmethod
    def _check_mode(cls, value: str) -> str:
        # Import qui dentro: le strategie importano questo modulo, in cima sarebbe circolare
        from app.strategies import REGISTRY
        if value not in REGISTRY:
            raise ValueError(f"Unknown mode '{value}'. Valid modes: {', '.join(REGISTRY)}")
        return value

    @field_validator("genres")
    @classmethod
    def _dedupe_genres(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(value))

    @model_validator(mode="after")
    def _check_mode_rules(self) -> "RecommendRequest":
        # In "similar" i campi del quiz vengono ignorati: non si validano.
        if self.mode == "similar":
            if self.movie_id is None:
                raise ValueError("movie_id is required when mode is 'similar'")
            return self
        if self.mode != "quiz":
            return self
        if self.tone is None:
            raise ValueError("tone is required when mode is 'quiz'")
        if self.tone not in TONE_PHRASES:
            raise ValueError(f"Unknown tone '{self.tone}'. Valid tones: {', '.join(TONE_PHRASES)}")
        if len(self.genres) > MAX_GENRES:
            raise ValueError(f"At most {MAX_GENRES} genres are allowed")
        if self.year_min is not None and self.year_max is not None and self.year_min > self.year_max:
            raise ValueError("year_min must not be greater than year_max")
        return self


class ResultItem(BaseModel):
    movie_id: int
    score: float


class Applied(BaseModel):
    genres: list[str]
    year_min: int | None
    year_max: int | None
    max_runtime: int | None


class RecommendResponse(BaseModel):
    results: list[ResultItem]
    relaxed_filters: list[str]
    exact_count: int | None = None
    applied: Applied | None
