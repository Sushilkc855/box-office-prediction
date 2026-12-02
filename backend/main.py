from contextlib import asynccontextmanager
from pathlib import Path as FilePath
from typing import AsyncIterator

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Path, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.schemas import (
    MAX_MOVIE_TITLE_LENGTH,
    MovieDetails,
    MovieSearchResponse,
    WeekendEstimateRequest,
    WeekendEstimateResponse,
)
from backend.services.box_office_estimator import estimate_weekend_gross
from backend.services.tmdb_client import TMDBClient, TMDBConfigurationError, TMDBServiceError

PROJECT_ROOT = FilePath(__file__).resolve().parent.parent
FRONTEND_DIR = PROJECT_ROOT / "frontend"
DEFAULT_SEARCH_RESULT_LIMIT = 3
MAX_SEARCH_RESULT_LIMIT = 20

load_dotenv(PROJECT_ROOT / ".env")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.tmdb_client = TMDBClient()
    yield
    await app.state.tmdb_client.close()


app = FastAPI(title="Box Office Estimator API", lifespan=lifespan)


def get_tmdb_client(request: Request) -> TMDBClient:
    return request.app.state.tmdb_client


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


@app.post("/api/predict", response_model=WeekendEstimateResponse)
async def predict_weekend_gross(estimate_request: WeekendEstimateRequest) -> WeekendEstimateResponse:
    return WeekendEstimateResponse(
        movie_title=estimate_request.movie_title,
        tmdb_id=estimate_request.tmdb_id,
        preview_gross_usd=estimate_request.preview_gross_usd,
        estimated_weekend_gross_usd=estimate_weekend_gross(estimate_request.preview_gross_usd),
    )


app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
