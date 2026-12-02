"""Async client for The Movie Database (TMDB) API.

The credential is read from the TMDB_API_KEY environment variable. Both TMDB
credential types are accepted:

* v4 "API Read Access Token" (a JWT starting with ``eyJ``), sent as a Bearer header
* v3 "API Key" (a 32-character hex string), sent as the ``api_key`` query parameter
"""

import os
from typing import Any, Optional

import httpx

from backend.schemas import MovieDetails, MovieSearchResult

TMDB_API_BASE_URL = "https://api.themoviedb.org/3"
TMDB_IMAGE_BASE_URL = "https://image.tmdb.org/t/p"
TMDB_MOVIE_PAGE_URL = "https://www.themoviedb.org/movie"
TMDB_LANGUAGE = "en-US"
POSTER_IMAGE_SIZE = "w342"
BACKDROP_IMAGE_SIZE = "w780"
REQUEST_TIMEOUT_SECONDS = 10.0
JWT_PREFIX = "eyJ"
US_COUNTRY_CODE = "US"
THEATRICAL_RELEASE_TYPE = 3

JsonObject = dict[str, Any]


class TMDBConfigurationError(RuntimeError):
    """Raised when no TMDB credential is configured."""


class TMDBServiceError(RuntimeError):
    """Raised when TMDB cannot be reached or responds with an error."""

    def __init__(self, message: str, status_code: int = 502) -> None:
        super().__init__(message)
        self.status_code = status_code


TMDB_ERROR_MESSAGES_BY_STATUS = {
    401: ("TMDB rejected the API key. Check TMDB_API_KEY in .env.", 502),
    404: ("Movie not found on TMDB.", 404),
    429: ("TMDB rate limit reached. Wait a moment and try again.", 429),
}


def build_image_url(image_path: Optional[str], image_size: str) -> Optional[str]:
    return f"{TMDB_IMAGE_BASE_URL}/{image_size}{image_path}" if image_path else None


def parse_release_year(release_date: Optional[str]) -> Optional[int]:
    year_text = (release_date or "")[:4]
    return int(year_text) if len(year_text) == 4 and year_text.isdigit() else None


def find_us_certification(release_dates_payload: JsonObject) -> Optional[str]:
    """Return the US age rating (e.g. PG-13), preferring the theatrical release."""
    for country_releases in release_dates_payload.get("results", []):
        if country_releases.get("iso_3166_1") != US_COUNTRY_CODE:
            continue
        releases_theatrical_first = sorted(
            country_releases.get("release_dates", []),
            key=lambda release: release.get("type") != THEATRICAL_RELEASE_TYPE,
        )
        for release in releases_theatrical_first:
            certification = (release.get("certification") or "").strip()
            if certification:
                return certification
    return None


class TMDBClient:
    def __init__(self, credential: Optional[str] = None) -> None:
        self._credential = (credential or os.getenv("TMDB_API_KEY", "")).strip()
        self._genre_names_by_id: Optional[dict[int, str]] = None
        self._http_client = httpx.AsyncClient(
            base_url=TMDB_API_BASE_URL, timeout=REQUEST_TIMEOUT_SECONDS
        )

    async def close(self) -> None:
        await self._http_client.aclose()

    async def search_movies(self, query: str, result_limit: int) -> list[MovieSearchResult]:
        search_payload = await self._request_json(
            "/search/movie", {"query": query, "include_adult": "false", "page": 1}
        )
        genre_names_by_id = await self._get_genre_names_by_id()
        return [
            self._to_search_result(movie_payload, genre_names_by_id)
            for movie_payload in search_payload.get("results", [])[:result_limit]
        ]

    async def get_movie_details(self, tmdb_id: int) -> MovieDetails:
        movie_payload = await self._request_json(
            f"/movie/{tmdb_id}", {"append_to_response": "release_dates"}
        )
        collection = movie_payload.get("belongs_to_collection") or {}
        return MovieDetails(
            tmdb_id=movie_payload["id"],
            title=self._get_title(movie_payload),
            tagline=movie_payload.get("tagline") or "",
            overview=movie_payload.get("overview") or "",
            release_date=movie_payload.get("release_date") or None,
            release_year=parse_release_year(movie_payload.get("release_date")),
            runtime_minutes=movie_payload.get("runtime") or None,
            genres=[genre["name"] for genre in movie_payload.get("genres", [])],
            us_certification=find_us_certification(movie_payload.get("release_dates") or {}),
            release_status=movie_payload.get("status"),
            vote_average=movie_payload.get("vote_average"),
            vote_count=movie_payload.get("vote_count"),
            budget_usd=movie_payload.get("budget") or None,
            revenue_usd=movie_payload.get("revenue") or None,
            collection_name=collection.get("name"),
            imdb_id=movie_payload.get("imdb_id"),
            poster_url=build_image_url(movie_payload.get("poster_path"), POSTER_IMAGE_SIZE),
            backdrop_url=build_image_url(movie_payload.get("backdrop_path"), BACKDROP_IMAGE_SIZE),
            tmdb_url=f"{TMDB_MOVIE_PAGE_URL}/{movie_payload['id']}",
        )

    async def _get_genre_names_by_id(self) -> dict[int, str]:
        """Fetch the genre list once and cache it; search results only include genre IDs."""
        if self._genre_names_by_id is None:
            genre_payload = await self._request_json("/genre/movie/list")
            self._genre_names_by_id = {
                genre["id"]: genre["name"] for genre in genre_payload.get("genres", [])
            }
        return self._genre_names_by_id

    async def _request_json(
        self, endpoint_path: str, query_params: Optional[JsonObject] = None
    ) -> JsonObject:
        if not self._credential:
            raise TMDBConfigurationError(
                "TMDB_API_KEY is not set. Add it to the .env file and restart the server."
            )

        params: JsonObject = {"language": TMDB_LANGUAGE, **(query_params or {})}
        headers = {"accept": "application/json"}
        if self._credential.startswith(JWT_PREFIX):
            headers["Authorization"] = f"Bearer {self._credential}"
        else:
            params["api_key"] = self._credential

        try:
            response = await self._http_client.get(endpoint_path, params=params, headers=headers)
        except httpx.HTTPError as error:
            raise TMDBServiceError("Could not reach TMDB. Try again in a moment.") from error

        if response.status_code in TMDB_ERROR_MESSAGES_BY_STATUS:
            message, status_code = TMDB_ERROR_MESSAGES_BY_STATUS[response.status_code]
            raise TMDBServiceError(message, status_code)
        if response.is_error:
            raise TMDBServiceError(f"TMDB returned an error (HTTP {response.status_code}).")
        return response.json()

    @staticmethod
    def _get_title(movie_payload: JsonObject) -> str:
        return movie_payload.get("title") or movie_payload.get("original_title") or "Untitled"

    @classmethod
    def _to_search_result(
        cls, movie_payload: JsonObject, genre_names_by_id: dict[int, str]
    ) -> MovieSearchResult:
        return MovieSearchResult(
            tmdb_id=movie_payload["id"],
            title=cls._get_title(movie_payload),
            release_date=movie_payload.get("release_date") or None,
            release_year=parse_release_year(movie_payload.get("release_date")),
            overview=movie_payload.get("overview") or "",
            genres=[
                genre_names_by_id[genre_id]
                for genre_id in movie_payload.get("genre_ids", [])
                if genre_id in genre_names_by_id
            ],
            vote_average=movie_payload.get("vote_average"),
            vote_count=movie_payload.get("vote_count"),
            poster_url=build_image_url(movie_payload.get("poster_path"), POSTER_IMAGE_SIZE),
        )
