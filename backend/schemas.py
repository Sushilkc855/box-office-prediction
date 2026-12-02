"""Request and response models shared by the API routes and services."""

from typing import Optional

from pydantic import BaseModel, Field, field_validator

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


class WeekendEstimateResponse(BaseModel):
    movie_title: str
    tmdb_id: Optional[int] = None
    preview_gross_usd: float
    estimated_weekend_gross_usd: int
