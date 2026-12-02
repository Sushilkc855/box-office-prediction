# Box Office Estimator

A web app for estimating a movie's 3-day domestic opening weekend box office from its Thursday preview gross, enriched with live movie metadata from [The Movie Database (TMDB)](https://www.themoviedb.org/).

## Roadmap

1. **Movie Lookup via TMDB API (Done)** — Search for a movie, choose from the top matching results (poster, year, genres, rating), and view full movie details.
2. **Box Office Prediction Model (Planned)** — Replace the fixed `8×` baseline multiplier with a trained model using movie features (genre, age rating, runtime, franchise, release window) and Thursday preview gross.
3. **LLM Research Layer (Planned)** — Combine the model prediction with online research (reviews, CinemaScore, Friday trends, competition) to produce an adjusted estimate with cited reasoning.

---

## Project Structure

```text
box-office-prediction/
├── .env                                 # Local secrets (git-ignored; holds TMDB_API_KEY)
├── .env.example                         # Template for creating .env
├── .gitignore                           # Git ignore rules (.env, .venv, __pycache__, etc.)
├── README.md                            # Project documentation
├── backend/                             # FastAPI backend (API + static file server)
│   ├── __init__.py                      # Marks backend/ as a Python package
│   ├── main.py                          # FastAPI app, lifecycle hooks, exception handlers, and routes
│   ├── requirements.txt                 # Python dependencies
│   ├── schemas.py                       # Pydantic request/response models and validation rules
│   └── services/                        # Business logic and external API integrations
│       ├── __init__.py                  # Marks backend/services/ as a Python package
│       ├── box_office_estimator.py      # Opening weekend calculation (8× baseline)
│       └── tmdb_client.py               # Async HTTP client for TMDB search and movie details
└── frontend/                            # Static client UI served by FastAPI
    ├── index.html                       # Single-page HTML layout (Tailwind CSS via CDN)
    ├── css/
    │   └── style.css                    # Minor custom CSS overrides (number inputs, [hidden])
    └── js/
        └── app.js                       # Search flow, movie details rendering, and estimate form logic
```

---

## Detailed File Documentation

### Root Files

- **`.env`** *(not committed to git)* — Stores your personal `TMDB_API_KEY`. Loaded on server startup via `python-dotenv`.
- **`.env.example`** — Safe-to-commit template showing the required environment variables.
- **`.gitignore`** — Prevents committing `.env`, `.venv/`, `__pycache__/`, and OS/editor files.
- **`README.md`** — Setup instructions, architecture overview, and API reference.

### Backend (`backend/`)

- **`backend/__init__.py`** — Required so Python treats `backend` as an importable package when running `uvicorn backend.main:app`.
- **`backend/main.py`** — Application entry point:
  - Loads `.env` and manages the `TMDBClient` lifecycle (`lifespan`) so the async HTTP client is created on startup and cleanly closed on shutdown.
  - Registers global exception handlers for `TMDBConfigurationError` (`503`) and `TMDBServiceError` (`404`, `429`, `502`).
  - Exposes the REST endpoints (`/api/movies/search`, `/api/movies/{tmdb_id}`, `/api/predict`) using FastAPI dependency injection (`get_tmdb_client`).
  - Mounts `frontend/` at `/` so one server handles both the UI and the API.
- **`backend/schemas.py`** — Defines the data contracts and input validation using Pydantic:
  - `MovieSearchResult` / `MovieSearchResponse` — Shape of search results returned to the UI.
  - `MovieDetails` — Full movie metadata (genres, runtime, US age rating, budget, revenue, collection/franchise, images, TMDB link).
  - `WeekendEstimateRequest` / `WeekendEstimateResponse` — Validates `movie_title`, optional `tmdb_id`, and `preview_gross_usd` (must be positive and ≤ $1,000,000,000).
- **`backend/requirements.txt`** — Lists Python packages (`fastapi`, `uvicorn`, `pydantic`, `httpx`, `python-dotenv`).
- **`backend/services/__init__.py`** — Marks `backend/services` as a Python package.
- **`backend/services/tmdb_client.py`** — Async client (`TMDBClient`) wrapping TMDB v3 endpoints with `httpx.AsyncClient`:
  - Supports both TMDB **v4 API Read Access Tokens** (Bearer header, auto-detected by `eyJ` prefix) and **v3 API Keys** (`api_key` query param).
  - `search_movies(query, result_limit)` — Queries `/search/movie`, resolves genre IDs to names using an in-memory cache (`_get_genre_names_by_id`), and returns `MovieSearchResult` objects.
  - `get_movie_details(tmdb_id)` — Queries `/movie/{id}?append_to_response=release_dates`, extracts the US theatrical age rating (`find_us_certification`), and returns a `MovieDetails` object.
  - Keeps the TMDB credential strictly on the server — it is never sent to the browser.
- **`backend/services/box_office_estimator.py`** — Contains `estimate_weekend_gross(preview_gross_usd)`, which currently multiplies the preview gross by `PREVIEW_TO_WEEKEND_MULTIPLIER` (`8`) and rounds to the nearest dollar. Isolated here so it can be swapped out for a trained ML model in Step 2 without changing routes or the frontend.

### Frontend (`frontend/`)

- **`frontend/index.html`** — Two-step single-page interface styled with Tailwind CSS (via CDN):
  1. **Search view** (`#movieSearchSection`): search bar and 3-column result card grid.
  2. **Details & Estimate view** (`#movieDetailsSection`): selected movie banner/poster/metadata, Thursday preview gross form, and formatted weekend estimate card.
  - Includes required TMDB attribution in the footer.
- **`frontend/js/app.js`** — Client-side application logic:
  - Groups DOM references in an `elements` map and centralizes API calls and error parsing in `fetchJson` / `getApiErrorMessage`.
  - Calls TMDB only on explicit user actions (submitting a search or clicking a movie card — never on page load or per keystroke).
  - Tracks `latestSearchRequestId` to ignore stale responses if multiple searches are submitted quickly.
  - Builds all dynamic DOM elements with `textContent` (no `innerHTML`) to avoid XSS issues.
- **`frontend/css/style.css`** — Small overrides for hiding number input spinners, disabled button states, and ensuring the HTML `[hidden]` attribute overrides Tailwind display utilities.

---

## How Data Flows

1. User enters a title (e.g. `Dune`) and clicks **Search** → Frontend calls `GET /api/movies/search?query=Dune&limit=3` → Backend queries TMDB `/search/movie` (and `/genre/movie/list` once, then caches it) → Frontend renders up to 3 movie cards.
2. User clicks a movie card → Frontend calls `GET /api/movies/{tmdb_id}` → Backend queries TMDB `/movie/{id}` → Frontend displays full movie details and reveals the preview gross input.
3. User enters a Thursday preview gross and clicks **Calculate Weekend Box Office** → Frontend calls `POST /api/predict` → Backend runs `estimate_weekend_gross` → Frontend displays the formatted USD estimate.

---

## Setup & Running Locally

Requires **Python 3.9+** and a free TMDB API credential from [themoviedb.org/settings/api](https://www.themoviedb.org/settings/api) (either the **v4 API Read Access Token** or the **v3 API Key** works).

From the project root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
```

Open `.env` and paste your TMDB credential after `TMDB_API_KEY=` (no quotes, no `Bearer ` prefix):

```env
TMDB_API_KEY=your_token_or_key_here
```

Start the server:

```bash
uvicorn backend.main:app --reload --port 8000
```

Open [http://localhost:8000](http://localhost:8000) in your browser.

> **Note:** `uvicorn --reload` watches Python files, not `.env`. If you edit `.env`, stop the server (`Ctrl+C`) and start it again.

---

## API Reference

### `GET /api/movies/search`

Search TMDB for movies.

- **Query parameters:**
  - `query` *(required)* — Non-blank movie title (1–200 characters).
  - `limit` *(optional, default `3`)* — Number of results to return (`1`–`20`).

**Example:** `GET /api/movies/search?query=dune&limit=3`

```json
{
  "query": "dune",
  "results": [
    {
      "tmdb_id": 693134,
      "title": "Dune: Part Two",
      "release_date": "2024-02-27",
      "release_year": 2024,
      "overview": "...",
      "genres": ["Science Fiction", "Adventure"],
      "vote_average": 8.2,
      "vote_count": 6000,
      "poster_url": "https://image.tmdb.org/t/p/w342/....jpg"
    }
  ]
}
```

### `GET /api/movies/{tmdb_id}`

Fetch full details for a single movie by its positive integer TMDB ID. Returns genres, runtime, US age rating (`us_certification`, e.g. `PG-13`), release date, status, franchise/collection (`collection_name`), budget, revenue, poster/backdrop URLs, and a link to TMDB.

### `POST /api/predict`

Calculate the estimated opening weekend gross from a Thursday preview gross.

**Request (`tmdb_id` is optional):**

```json
{
  "movie_title": "Dune: Part Two",
  "tmdb_id": 693134,
  "preview_gross_usd": 12000000
}
```

**Response:**

```json
{
  "movie_title": "Dune: Part Two",
  "tmdb_id": 693134,
  "preview_gross_usd": 12000000,
  "estimated_weekend_gross_usd": 96000000
}
```

### Error Responses

| Status | Meaning |
| --- | --- |
| `404` | Movie ID not found on TMDB |
| `422` | Invalid input (empty query, out-of-range limit, non-positive or > $1B preview gross) |
| `429` | TMDB rate limit reached |
| `502` | TMDB rejected the API key or could not be reached |
| `503` | `TMDB_API_KEY` is missing from `.env` |

---

## Attribution

This product uses the TMDB API but is not endorsed or certified by TMDB.
