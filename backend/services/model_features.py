"""Feature engineering shared by model training (ml/train.py) and the live API.

Keeping one implementation guarantees the model sees identically built inputs
during training and prediction. Only the standard library is used here so the
API server does not need pandas.
"""

import math
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

# Preview start options, listed for the estimate form. The value is how many
# hours before Friday 12AM the previews began.
PREVIEW_START_HOURS_BEFORE_FRIDAY = {
    "10AM THU": 14,
    "12PM THU": 12,
    "1PM THU": 11,
    "2PM THU": 10,
    "3PM THU": 9,
    "4PM THU": 8,
    "5PM THU": 7,
    "6PM THU": 6,
    "7PM THU": 5,
    "8PM THU": 4,
    "9PM THU": 3,
    "10PM THU": 2,
    "12AM FRI": 0,
}
DEFAULT_PREVIEW_HOURS_BEFORE_FRIDAY = 5  # 7PM THU, the most common start time
_PREVIEW_TIME_PATTERN = re.compile(r"^(\d{1,2})(?::(\d{2}))?\s*(AM|PM)\s+(THU|FRI)$")

# Distributor groups offered in the form; anything else counts as "Other".
DISTRIBUTOR_GROUPS = ("Disney", "Universal", "Warner Bros.", "Paramount", "Sony", "Lionsgate", "Fox", "Amazon MGM")
OTHER_DISTRIBUTOR = "Other"
_DISTRIBUTOR_KEYWORDS = (  # first match wins, checked against the first listed company
    ("disney", "Disney"),
    ("universal", "Universal"),
    ("warner", "Warner Bros."),
    ("new line", "Warner Bros."),
    ("paramount", "Paramount"),
    ("sony", "Sony"),
    ("columbia", "Sony"),
    ("lionsgate", "Lionsgate"),
    ("summit", "Lionsgate"),
    ("fox", "Fox"),
    ("amazon", "Amazon MGM"),
    ("mgm", "Amazon MGM"),
    ("united artists", "Amazon MGM"),
)

MODEL_GENRES = (
    "Action", "Adventure", "Animation", "Comedy", "Crime", "Drama", "Family", "Fantasy",
    "Horror", "Music", "Mystery", "Romance", "Science Fiction", "Thriller",
)
MODEL_CERTIFICATIONS = ("G", "PG", "PG-13", "R")
DEFAULT_RUNTIME_MINUTES = 110

BASE_FEATURE_SET = "base"
TMDB_FEATURE_SET = "tmdb"


@dataclass
class MovieFeatureInput:
    """Everything the model may use about one movie, before encoding."""

    preview_gross_usd: float
    release_date: Optional[date] = None
    preview_start_time: Optional[str] = None
    distributor: Optional[str] = None
    includes_early_screenings: bool = False
    # TMDB-derived fields (used by the "tmdb" feature set only)
    genres: list = field(default_factory=list)
    us_certification: Optional[str] = None
    runtime_minutes: Optional[int] = None
    is_sequel: bool = False


def parse_preview_hours_before_friday(preview_start_time: Optional[str]) -> Optional[float]:
    """Convert e.g. "7PM THU" or "2:30PM THU" to hours before Friday 12AM (5.0, 9.5)."""
    match = _PREVIEW_TIME_PATTERN.match((preview_start_time or "").strip().upper())
    if not match:
        return None
    hour_text, minute_text, meridiem, weekday = match.groups()
    hour = int(hour_text) % 12 + (12 if meridiem == "PM" else 0)
    clock_hours = hour + int(minute_text or 0) / 60
    return 24 - clock_hours if weekday == "THU" else -clock_hours


def normalize_distributor(distributor: Optional[str]) -> str:
    if distributor in DISTRIBUTOR_GROUPS:
        return distributor
    primary_company = (distributor or "").split("/")[0].strip().lower()
    for keyword, group in _DISTRIBUTOR_KEYWORDS:
        if keyword in primary_company:
            return group
    return OTHER_DISTRIBUTOR


def normalize_certification(certification: Optional[str]) -> Optional[str]:
    certification = (certification or "").strip().upper()
    return certification if certification in MODEL_CERTIFICATIONS else None


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    """n-th given weekday of a month (n=-1 for the last one). Monday is 0."""
    if n > 0:
        first = date(year, month, 1)
        return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))
    next_month = date(year + month // 12, month % 12 + 1, 1)
    last = next_month - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def is_long_weekend(release_date: date) -> bool:
    """True if the opening Fri-Sun leads into a US Monday holiday (MLK, Presidents', Memorial, Labor)."""
    monday = release_date + timedelta(days=(0 - release_date.weekday()) % 7)
    year = monday.year
    holiday_mondays = {
        _nth_weekday(year, 1, 0, 3),   # MLK Day
        _nth_weekday(year, 2, 0, 3),   # Presidents' Day
        _nth_weekday(year, 5, 0, -1),  # Memorial Day
        _nth_weekday(year, 9, 0, 1),   # Labor Day
    }
    return monday in holiday_mondays and (monday - release_date).days <= 3


def _release_date_features(release_date: Optional[date]) -> dict:
    if release_date is None:
        release_date = date.today()
    month_angle = 2 * math.pi * (release_date.month - 1) / 12
    day_of_year = release_date.timetuple().tm_yday
    return {
        "release_year": float(release_date.year),
        "month_sin": math.sin(month_angle),
        "month_cos": math.cos(month_angle),
        "is_summer": float(5 <= release_date.month <= 8),
        "is_christmas_window": float(release_date.month == 12 and release_date.day >= 15),
        "is_thanksgiving_window": float(release_date.month == 11 and release_date.day >= 17),
        "is_long_weekend": float(is_long_weekend(release_date)),
        "is_pandemic_era": float(date(2020, 3, 1) <= release_date <= date(2021, 12, 31)),
        "day_of_year": float(day_of_year),
    }


def build_features(movie: MovieFeatureInput, feature_set: str) -> dict:
    """Return an ordered {feature_name: float} mapping for the requested feature set."""
    preview_hours = parse_preview_hours_before_friday(movie.preview_start_time)
    distributor_group = normalize_distributor(movie.distributor)

    features = {
        "log_preview_gross": math.log(movie.preview_gross_usd),
        "preview_hours_before_friday": (
            preview_hours if preview_hours is not None else DEFAULT_PREVIEW_HOURS_BEFORE_FRIDAY
        ),
        "preview_start_known": float(preview_hours is not None),
        "includes_early_screenings": float(movie.includes_early_screenings),
        **_release_date_features(movie.release_date),
    }
    for group in (*DISTRIBUTOR_GROUPS, OTHER_DISTRIBUTOR):
        features[f"distributor_{group}"] = float(distributor_group == group)

    if feature_set == TMDB_FEATURE_SET:
        genres = set(movie.genres or [])
        for genre in MODEL_GENRES:
            features[f"genre_{genre}"] = float(genre in genres)
        certification = normalize_certification(movie.us_certification)
        for rating in MODEL_CERTIFICATIONS:
            features[f"rating_{rating}"] = float(certification == rating)
        features["runtime_minutes"] = float(movie.runtime_minutes or DEFAULT_RUNTIME_MINUTES)
        features["runtime_known"] = float(bool(movie.runtime_minutes))
        features["is_sequel"] = float(movie.is_sequel)
    elif feature_set != BASE_FEATURE_SET:
        raise ValueError(f"Unknown feature set: {feature_set}")

    return features
