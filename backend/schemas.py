"""Request and response models shared by the API routes and services."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator

from backend.services.model_features import (
    DISTRIBUTOR_GROUPS,
    OTHER_DISTRIBUTOR,
    PREVIEW_START_HOURS_BEFORE_FRIDAY,
)

MAX_MOVIE_TITLE_LENGTH = 200
MAX_PREVIEW_GROSS_USD = 1_000_000_000


class MovieSearchResult(BaseModel):
    tmdb_id: int
    title: str
    release_date: Optional[str] = None
    release_year: Optional[int] = None
    overview: str = ""
    genres: list[str] = []
    vote_average: Optional[float] = None
    vote_count: Optional[int] = None
    poster_url: Optional[str] = None


class MovieSearchResponse(BaseModel):
    query: str
    results: list[MovieSearchResult]


class MovieDetails(BaseModel):
    tmdb_id: int
    title: str
    tagline: str = ""
    overview: str = ""
    release_date: Optional[str] = None
    release_year: Optional[int] = None
    runtime_minutes: Optional[int] = None
    genres: list[str] = []
    us_certification: Optional[str] = None
    us_release_date: Optional[str] = None
    is_sequel: bool = False
    release_status: Optional[str] = None
    vote_average: Optional[float] = None
    vote_count: Optional[int] = None
    budget_usd: Optional[int] = None
    revenue_usd: Optional[int] = None
    collection_name: Optional[str] = None
    imdb_id: Optional[str] = None
    poster_url: Optional[str] = None
    backdrop_url: Optional[str] = None
    tmdb_url: str


class WeekendEstimateRequest(BaseModel):
    movie_title: str = Field(min_length=1, max_length=MAX_MOVIE_TITLE_LENGTH)
    preview_gross_usd: float = Field(gt=0, allow_inf_nan=False)
    tmdb_id: Optional[int] = Field(default=None, gt=0)
    preview_start_time: Optional[str] = None
    distributor: Optional[str] = None
    includes_early_screenings: bool = False

    @field_validator("movie_title", mode="before")
    @classmethod
    def strip_movie_title(cls, movie_title: object) -> object:
        return movie_title.strip() if isinstance(movie_title, str) else movie_title

    @field_validator("preview_gross_usd")
    @classmethod
    def reject_unrealistic_preview_gross(cls, preview_gross_usd: float) -> float:
        if preview_gross_usd > MAX_PREVIEW_GROSS_USD:
            raise ValueError("The estimate is too large. Enter a smaller preview amount.")
        return preview_gross_usd

    @field_validator("preview_start_time", "distributor", mode="before")
    @classmethod
    def blank_to_none(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @field_validator("preview_start_time")
    @classmethod
    def check_preview_start_time(cls, preview_start_time: Optional[str]) -> Optional[str]:
        if preview_start_time is not None and preview_start_time not in PREVIEW_START_HOURS_BEFORE_FRIDAY:
            raise ValueError("Choose a preview start time from the list.")
        return preview_start_time

    @field_validator("distributor")
    @classmethod
    def check_distributor(cls, distributor: Optional[str]) -> Optional[str]:
        if distributor is not None and distributor not in (*DISTRIBUTOR_GROUPS, OTHER_DISTRIBUTOR):
            raise ValueError("Choose a distributor from the list.")
        return distributor


class WeekendEstimateResponse(BaseModel):
    movie_title: str
    tmdb_id: Optional[int] = None
    preview_gross_usd: float
    estimated_weekend_gross_usd: int
    low_estimate_usd: Optional[int] = None
    high_estimate_usd: Optional[int] = None
    multiplier: float
    model_version: str
    uses_tmdb_features: bool = False


class ModelOptions(BaseModel):
    """Choices for the estimate form, so the frontend and model stay in sync."""

    preview_start_times: list[str]
    distributors: list[str]
    model_version: str
