"""Match each movie in the training CSV to TMDB and add its TMDB features.

Usage (from the project root, needs TMDB_API_KEY in .env and network access):
    .venv/bin/python -m ml.enrich_tmdb

Writes ml/data/us_box_office_previews_tmdb.csv with these extra columns:
    tmdb_id, tmdb_title, tmdb_match (exact / fuzzy / none), tmdb_genres (pipe-separated),
    tmdb_us_certification, tmdb_runtime_minutes, tmdb_is_sequel, tmdb_collection

Lookups are cached in ml/data/tmdb_cache.json so reruns are fast. To fix a bad
match, put the correct id in ml/data/tmdb_overrides.csv (columns: title,release_year,tmdb_id).
"""

import asyncio
import json
import re
import unicodedata
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd
from dotenv import load_dotenv

from backend.services.tmdb_client import TMDBClient, TMDBServiceError

ML_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = ML_DIR.parent
RAW_DATA_PATH = ML_DIR / "data" / "us_box_office_previews.csv"
OUTPUT_PATH = ML_DIR / "data" / "us_box_office_previews_tmdb.csv"
CACHE_PATH = ML_DIR / "data" / "tmdb_cache.json"
OVERRIDES_PATH = ML_DIR / "data" / "tmdb_overrides.csv"
MAX_CONCURRENT_REQUESTS = 6
SEARCH_RESULT_LIMIT = 10
MAX_DATE_GAP_DAYS = 400  # reject candidates released far from the US opening


def normalize_title(title: str) -> str:
    ascii_title = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    ascii_title = ascii_title.lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", "", ascii_title)


def _date_gap_days(candidate_date: Optional[str], release_date: date) -> int:
    try:
        return abs((date.fromisoformat(candidate_date or "") - release_date).days)
    except ValueError:
        return 10_000


async def find_tmdb_match(client: TMDBClient, title: str, release_date: date) -> tuple:
    """Return (tmdb_id, match_quality) for the best search result, or (None, "none")."""
    wanted = normalize_title(title)
    search_queries = [(title, release_date.year), (title, None)]
    if ":" in title:  # TMDB sometimes drops subtitles, e.g. "Mission: Impossible - ..."
        search_queries.append((title.split(":")[0], release_date.year))

    for query, year in search_queries:
        results = await client.search_movies(query, SEARCH_RESULT_LIMIT, release_year=year)
        candidates = [r for r in results if _date_gap_days(r.release_date, release_date) <= MAX_DATE_GAP_DAYS]
        if not candidates:
            continue
        exact = [r for r in candidates if normalize_title(r.title) == wanted]
        pool, quality = (exact, "exact") if exact else (candidates, "fuzzy")
        best = min(pool, key=lambda r: _date_gap_days(r.release_date, release_date))
        return best.tmdb_id, quality
    return None, "none"


async def enrich_row(client: TMDBClient, semaphore: asyncio.Semaphore, row: dict, override_id: Optional[int]) -> dict:
    release_date = date.fromisoformat(row["release_date"])
    async with semaphore:
        try:
            if override_id:
                tmdb_id, quality = override_id, "override"
            else:
                tmdb_id, quality = await find_tmdb_match(client, row["title"], release_date)
            if tmdb_id is None:
                return {"tmdb_match": "none"}
            details = await client.get_movie_details(tmdb_id)
        except TMDBServiceError as error:
            print(f"  ! {row['title']} ({release_date.year}): {error}")
            return {"tmdb_match": "error"}
    return {
        "tmdb_id": details.tmdb_id,
        "tmdb_title": details.title,
        "tmdb_match": quality,
        "tmdb_genres": "|".join(details.genres),
        "tmdb_us_certification": details.us_certification,
        "tmdb_runtime_minutes": details.runtime_minutes,
        "tmdb_is_sequel": details.is_sequel,
        "tmdb_collection": details.collection_name,
    }


def load_overrides() -> dict:
    if not OVERRIDES_PATH.exists():
        return {}
    overrides = pd.read_csv(OVERRIDES_PATH)
    return {(str(r.title), int(r.release_year)): int(r.tmdb_id) for r in overrides.itertuples()}


async def main() -> None:
    load_dotenv(PROJECT_ROOT / ".env")
    movies = pd.read_csv(RAW_DATA_PATH)
    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
    overrides = load_overrides()
    client = TMDBClient()
    semaphore = asyncio.Semaphore(MAX_CONCURRENT_REQUESTS)

    async def enrich(row: dict) -> dict:
        override_id = overrides.get((row["title"], int(row["release_year"])))
        cache_key = f"{row['title']}|{row['release_date']}|{override_id or ''}"
        if cache_key not in cache or cache[cache_key].get("tmdb_match") == "error":
            cache[cache_key] = await enrich_row(client, semaphore, row, override_id)
        return cache[cache_key]

    try:
        enriched_rows = await asyncio.gather(*(enrich(row) for row in movies.to_dict("records")))
    finally:
        await client.close()
        CACHE_PATH.write_text(json.dumps(cache, indent=1, sort_keys=True))

    tmdb_columns = pd.DataFrame(enriched_rows, index=movies.index)
    movies = movies.drop(columns=["tmdb_id"]).join(tmdb_columns)
    movies["tmdb_id"] = movies["tmdb_id"].astype("Int64")
    movies.to_csv(OUTPUT_PATH, index=False)

    print(f"Wrote {OUTPUT_PATH}")
    print(movies["tmdb_match"].value_counts().to_string())
    to_review = movies[movies["tmdb_match"].isin(["fuzzy", "none", "error"])]
    if len(to_review):
        print("\nCheck these matches (fix via ml/data/tmdb_overrides.csv):")
        print(to_review[["title", "release_year", "tmdb_title", "tmdb_id", "tmdb_match"]].to_string(index=False))


if __name__ == "__main__":
    asyncio.run(main())
