from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from datetime import date
from typing import AsyncIterator, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from backend.schemas import (
    MAX_MOVIE_TITLE_LENGTH,
    ModelOptions,
    MovieDetails,
    MovieSearchResponse,
    WeekendEstimateRequest,
    WeekendEstimateResponse,
)
from backend.services.box_office_estimator import WeekendModel
from backend.services.model_features import (
    DISTRIBUTOR_GROUPS,
    OTHER_DISTRIBUTOR,
    PREVIEW_START_HOURS_BEFORE_FRIDAY,
    MovieFeatureInput,
)
from backend.services.tmdb_client import TMDBClient, TMDBConfigurationError, TMDBServiceError

PROJECT_ROOT = FilePath(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DEFAULT_SEARCH_RESULT_LIMIT = 3
MAX_SEARCH_RESULT_LIMIT = 20

load_dotenv(PROJECT_ROOT / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.tmdb_client = TMDBClient()
    app.state.weekend_model = WeekendModel.load()
    yield
    await app.state.tmdb_client.close()


app = FastAPI(title="Box Office Estimator API", lifespan=lifespan)


class RevalidatedStaticFiles(StaticFiles):
    """Serve frontend files with "no-cache" so browsers pick up new deploys.

    Browsers still keep a copy, but check with the server (via ETag) before using
    it, so an old app.js is never paired with a newer index.html.
    """

    async def get_response(self, path: str, scope: Scope) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def get_tmdb_client(request: Request) -> TMDBClient:
    return request.app.state.tmdb_client


def get_weekend_model(request: Request) -> WeekendModel:
    return request.app.state.weekend_model


def parse_iso_date(date_text: Optional[str]) -> Optional[date]:
    try:
        return date.fromisoformat(date_text) if date_text else None
    except ValueError:
        return None


@app.exception_handler(TMDBConfigurationError)
async def handle_tmdb_configuration_error(_: Request, error: TMDBConfigurationError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": str(error)})


@app.exception_handler(TMDBServiceError)
async def handle_tmdb_service_error(_: Request, error: TMDBServiceError) -> JSONResponse:
    return JSONResponse(status_code=error.status_code, content={"detail": str(error)})


@app.get("/api/movies/search", response_model=MovieSearchResponse)
async def search_movies(
    query: str = Query(min_length=1, max_length=MAX_MOVIE_TITLE_LENGTH, pattern=r"\S"),
    limit: int = Query(default=DEFAULT_SEARCH_RESULT_LIMIT, ge=1, le=MAX_SEARCH_RESULT_LIMIT),
    tmdb_client: TMDBClient = Depends(get_tmdb_client),
) -> MovieSearchResponse:
    search_query = query.strip()
    movies = await tmdb_client.search_movies(search_query, limit)
    return MovieSearchResponse(query=search_query, results=movies)


@app.get("/api/movies/{tmdb_id}", response_model=MovieDetails)
async def get_movie_details(
    tmdb_id: int = Path(gt=0),
    tmdb_client: TMDBClient = Depends(get_tmdb_client),
) -> MovieDetails:
    return await tmdb_client.get_movie_details(tmdb_id)


@app.get("/healthz")
async def healthz(weekend_model: WeekendModel = Depends(get_weekend_model)) -> dict[str, object]:
    return {
        "status": "ok",
        "model_version": weekend_model.version,
        "model_loaded": weekend_model.is_loaded,
    }


@app.get("/api/model", response_model=ModelOptions)
async def get_model_options(weekend_model: WeekendModel = Depends(get_weekend_model)) -> ModelOptions:
    return ModelOptions(
        preview_start_times=list(PREVIEW_START_HOURS_BEFORE_FRIDAY),
        distributors=[*DISTRIBUTOR_GROUPS, OTHER_DISTRIBUTOR],
        model_version=weekend_model.version,
    )


@app.post("/api/predict", response_model=WeekendEstimateResponse)
async def predict_weekend_gross(
    estimate_request: WeekendEstimateRequest,
    tmdb_client: TMDBClient = Depends(get_tmdb_client),
    weekend_model: WeekendModel = Depends(get_weekend_model),
) -> WeekendEstimateResponse:
    movie = MovieFeatureInput(
        preview_gross_usd=estimate_request.preview_gross_usd,
        preview_start_time=estimate_request.preview_start_time,
        distributor=estimate_request.distributor,
        includes_early_screenings=estimate_request.includes_early_screenings,
    )
    # Movie details come from TMDB on the server, not from the browser, so the
    # model always sees the same kind of data it was trained on (including
    # release_date for the base feature set).
    fetched_tmdb = False
    if estimate_request.tmdb_id and weekend_model.is_loaded:
        details = await tmdb_client.get_movie_details(estimate_request.tmdb_id)
        movie.release_date = parse_iso_date(details.us_release_date or details.release_date)
        movie.genres = details.genres
        movie.us_certification = details.us_certification
        movie.runtime_minutes = details.runtime_minutes
        movie.is_sequel = details.is_sequel
        fetched_tmdb = True

    estimate = weekend_model.predict(movie)
    return WeekendEstimateResponse(
        movie_title=estimate_request.movie_title,
        tmdb_id=estimate_request.tmdb_id,
        preview_gross_usd=estimate_request.preview_gross_usd,
        estimated_weekend_gross_usd=estimate.estimated_weekend_gross_usd,
        low_estimate_usd=estimate.low_estimate_usd,
        high_estimate_usd=estimate.high_estimate_usd,
        multiplier=estimate.multiplier,
        model_version=estimate.model_version,
        uses_tmdb_features=fetched_tmdb and weekend_model.uses_tmdb_features,
    )


app.mount("/", RevalidatedStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
