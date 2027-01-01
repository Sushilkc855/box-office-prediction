from typing import Optional

from fastapi.testclient import TestClient

from backend.main import app, get_tmdb_client, get_weekend_model
from backend.schemas import MovieDetails
from backend.services.box_office_estimator import WeekendModel


class FakeTMDBClient:
    def __init__(self, genres: list[str]) -> None:
        self.genres = genres

    async def get_movie_details(self, tmdb_id: int) -> MovieDetails:
        return MovieDetails(
            tmdb_id=tmdb_id, title="Test Movie", release_date="2025-07-04", us_release_date="2025-07-04",
            genres=self.genres, us_certification="PG", runtime_minutes=100, is_sequel=True,
            tmdb_url=f"https://www.themoviedb.org/movie/{tmdb_id}",
        )

    async def close(self) -> None:
        pass


def predict(payload: dict, genres: Optional[list] = None, model: Optional[WeekendModel] = None):
    app.dependency_overrides[get_tmdb_client] = lambda: FakeTMDBClient(genres or [])
    if model is not None:
        app.dependency_overrides[get_weekend_model] = lambda: model
    try:
        with TestClient(app) as client:
            return client.post("/api/predict", json=payload)
    finally:
        app.dependency_overrides.clear()


def test_trained_model_returns_estimate_with_range():
    response = predict({"movie_title": "Test", "tmdb_id": 1, "preview_gross_usd": 10_000_000, "preview_start_time": "3PM THU"})
    assert response.status_code == 200
    body = response.json()
    assert body["low_estimate_usd"] < body["estimated_weekend_gross_usd"] < body["high_estimate_usd"]
    assert 2 < body["multiplier"] < 40


def test_family_films_get_a_higher_multiplier_than_horror():
    payload = {"movie_title": "Test", "tmdb_id": 1, "preview_gross_usd": 5_000_000}
    family = predict(payload, genres=["Family", "Animation"]).json()
    horror = predict(payload, genres=["Horror"]).json()
    assert family["multiplier"] > horror["multiplier"]


def test_falls_back_to_8x_without_a_model():
    response = predict({"movie_title": "Test", "preview_gross_usd": 1_000_000}, model=WeekendModel(None))
    assert response.json()["estimated_weekend_gross_usd"] == 8_000_000
    assert response.json()["model_version"] == "baseline-8x"


def test_rejects_unknown_form_choices():
    response = predict({"movie_title": "Test", "preview_gross_usd": 1_000_000, "preview_start_time": "11PM WED"})
    assert response.status_code == 422


def test_model_options_endpoint():
    with TestClient(app) as client:
        options = client.get("/api/model").json()
    assert "7PM THU" in options["preview_start_times"] and "Other" in options["distributors"]


def test_healthz_reports_loaded_model():
    with TestClient(app) as client:
        health = client.get("/healthz").json()
    assert health["status"] == "ok"
    assert health["model_loaded"] is True


def test_predict_without_tmdb_id_marks_tmdb_features_unused():
    response = predict({"movie_title": "Test", "preview_gross_usd": 5_000_000})
    assert response.status_code == 200
    assert response.json()["uses_tmdb_features"] is False


def test_base_model_still_uses_tmdb_release_date():
    class SpyTMDBClient(FakeTMDBClient):
        def __init__(self) -> None:
            super().__init__(["Horror"])
            self.called = False

        async def get_movie_details(self, tmdb_id: int) -> MovieDetails:
            self.called = True
            return await super().get_movie_details(tmdb_id)

    class ConstantModel:
        def predict(self, rows):
            return [2.0]

    base_bundle = {
        "model": ConstantModel(),
        "version": "base-test",
        "feature_set": "base",
        "feature_names": ["log_preview_gross", "release_year"],
        "interval_log_residuals": {"low": -0.2, "high": 0.2},
    }
    spy = SpyTMDBClient()
    app.dependency_overrides[get_tmdb_client] = lambda: spy
    app.dependency_overrides[get_weekend_model] = lambda: WeekendModel(base_bundle)
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/predict",
                json={"movie_title": "Test", "tmdb_id": 42, "preview_gross_usd": 1_000_000},
            )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert spy.called is True
    assert response.json()["uses_tmdb_features"] is False
