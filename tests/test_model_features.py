from datetime import date

import pytest

from backend.services.model_features import (
    BASE_FEATURE_SET,
    TMDB_FEATURE_SET,
    MovieFeatureInput,
    build_features,
    is_long_weekend,
    normalize_distributor,
    parse_preview_hours_before_friday,
)


@pytest.mark.parametrize(
    "start_time, expected_hours",
    [("7PM THU", 5), ("2PM THU", 10), ("2:30PM THU", 9.5), ("12PM THU", 12), ("12AM FRI", 0), ("THU", None), ("N/A THU", None), (None, None)],
)
def test_parse_preview_hours_before_friday(start_time, expected_hours):
    assert parse_preview_hours_before_friday(start_time) == expected_hours


@pytest.mark.parametrize(
    "raw, group",
    [("Disney / 20th Century", "Disney"), ("Warner / New Line", "Warner Bros."), ("Sony / Screen Gems", "Sony"),
     ("Lionsgate / Summit", "Lionsgate"), ("United Artists / MGM", "Amazon MGM"), ("A24", "Other"), ("Paramount", "Paramount"), (None, "Other")],
)
def test_normalize_distributor(raw, group):
    assert normalize_distributor(raw) == group


def test_long_weekends():
    assert is_long_weekend(date(2025, 5, 23))  # Memorial Day weekend
    assert is_long_weekend(date(2024, 8, 30))  # Labor Day weekend
    assert not is_long_weekend(date(2025, 6, 6))


def test_feature_sets_have_stable_names():
    movie = MovieFeatureInput(preview_gross_usd=10_000_000, release_date=date(2025, 7, 4), genres=["Family", "Animation"],
                              us_certification="PG", runtime_minutes=95, is_sequel=True)
    base = build_features(movie, BASE_FEATURE_SET)
    tmdb = build_features(movie, TMDB_FEATURE_SET)
    assert list(base) == list(tmdb)[: len(base)]
    assert tmdb["genre_Family"] == 1.0 and tmdb["genre_Horror"] == 0.0
    assert tmdb["rating_PG"] == 1.0 and tmdb["is_sequel"] == 1.0
    assert base["preview_start_known"] == 0.0  # unknown start time is imputed, not dropped
