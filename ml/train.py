"""Train the opening-weekend model and save it for the API.

Usage (from the project root):
    .venv/bin/python -m ml.train                  # base features, original CSV
    .venv/bin/python -m ml.train --features tmdb  # adds TMDB features (run ml.enrich_tmdb first)

The model predicts log(weekend gross / preview gross), i.e. the preview
multiplier, then converts back to dollars. Saved files:
    ml/models/weekend_model.joblib  - model bundle loaded by the API
    ml/models/metrics.json          - evaluation report
"""

import argparse
import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

import warnings

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import clone
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import GradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import RidgeCV
from sklearn.model_selection import RepeatedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from backend.services.model_features import (
    BASE_FEATURE_SET,
    TMDB_FEATURE_SET,
    MovieFeatureInput,
    build_features,
)

ML_DIR = Path(__file__).resolve().parent
RAW_DATA_PATH = ML_DIR / "data" / "us_box_office_previews.csv"
ENRICHED_DATA_PATH = ML_DIR / "data" / "us_box_office_previews_tmdb.csv"
MODEL_DIR = ML_DIR / "models"
TEST_FROM_YEAR = 2025  # hold out the most recent movies for a realistic check
BASELINE_MULTIPLIER = 8
INTERVAL_QUANTILES = (0.1, 0.9)
RANDOM_STATE = 42

# numpy 2.0 + Apple's Accelerate library emit spurious matmul warnings on macOS;
# the results are correct (see numpy issue #26669), so hide just those.
warnings.filterwarnings("ignore", message=".*encountered in matmul", category=RuntimeWarning)


def load_movies(feature_set: str) -> pd.DataFrame:
    data_path = ENRICHED_DATA_PATH if feature_set == TMDB_FEATURE_SET else RAW_DATA_PATH
    movies = pd.read_csv(data_path)
    movies = movies[(movies["preview_gross_usd"] > 0) & (movies["weekend_1_gross_usd"] > 0)].copy()
    movies["release_date"] = pd.to_datetime(movies["release_date"]).dt.date
    return movies.reset_index(drop=True)


def _optional(value):
    return None if pd.isna(value) else value


def row_to_feature_input(row: pd.Series) -> MovieFeatureInput:
    notes = str(_optional(row.get("notes")) or "").lower()
    genres_text = _optional(row.get("tmdb_genres"))
    runtime = _optional(row.get("tmdb_runtime_minutes"))
    return MovieFeatureInput(
        preview_gross_usd=float(row["preview_gross_usd"]),
        release_date=row["release_date"],
        preview_start_time=_optional(row.get("preview_start_time")),
        distributor=_optional(row.get("distributor")),
        includes_early_screenings="sneak" in notes or "screening" in notes,
        genres=genres_text.split("|") if genres_text else [],
        us_certification=_optional(row.get("tmdb_us_certification")),
        runtime_minutes=int(runtime) if runtime is not None else None,
        is_sequel=bool(_optional(row.get("tmdb_is_sequel")) or False),
    )


def build_matrix(movies: pd.DataFrame, feature_set: str):
    feature_rows = [build_features(row_to_feature_input(row), feature_set) for _, row in movies.iterrows()]
    feature_names = list(feature_rows[0])
    features = np.array([[row[name] for name in feature_names] for row in feature_rows])
    target = np.log(movies["weekend_1_gross_usd"].to_numpy() / movies["preview_gross_usd"].to_numpy())
    return features, target, feature_names


def candidate_models() -> dict:
    return {
        "median_multiplier": DummyRegressor(strategy="median"),
        "ridge": make_pipeline(StandardScaler(), RidgeCV(alphas=np.logspace(-2, 3, 30))),
        "random_forest": RandomForestRegressor(
            n_estimators=400, min_samples_leaf=5, max_features=0.5, random_state=RANDOM_STATE
        ),
        "gradient_boosting": GradientBoostingRegressor(
            n_estimators=300, learning_rate=0.03, max_depth=3, subsample=0.8,
            min_samples_leaf=10, loss="huber", random_state=RANDOM_STATE,
        ),
    }


def dollar_metrics(preview: np.ndarray, actual_weekend: np.ndarray, predicted_log_multiplier: np.ndarray) -> dict:
    predicted_weekend = preview * np.exp(predicted_log_multiplier)
    abs_pct_error = np.abs(predicted_weekend - actual_weekend) / actual_weekend
    return {
        "median_abs_pct_error": round(float(np.median(abs_pct_error)) * 100, 1),
        "mean_abs_pct_error": round(float(np.mean(abs_pct_error)) * 100, 1),
        "mae_usd": round(float(np.mean(np.abs(predicted_weekend - actual_weekend)))),
        "within_20_pct": round(float(np.mean(abs_pct_error <= 0.2)) * 100, 1),
        "n": int(len(actual_weekend)),
    }


def evaluate(models: dict, features, target, movies: pd.DataFrame) -> tuple:
    preview = movies["preview_gross_usd"].to_numpy()
    weekend = movies["weekend_1_gross_usd"].to_numpy()
    is_test = (movies["release_date"] >= date(TEST_FROM_YEAR, 1, 1)).to_numpy()
    baseline = np.full(len(target), math.log(BASELINE_MULTIPLIER))

    report = {
        "baseline_8x": {
            "holdout": dollar_metrics(preview[is_test], weekend[is_test], baseline[is_test]),
            "cross_validation": dollar_metrics(preview, weekend, baseline),
        }
    }
    out_of_fold, holdout_residuals = {}, {}
    cv = RepeatedKFold(n_splits=5, n_repeats=3, random_state=RANDOM_STATE)
    for name, model in models.items():
        holdout_model = clone(model).fit(features[~is_test], target[~is_test])
        holdout_prediction = holdout_model.predict(features[is_test])
        holdout_residuals[name] = target[is_test] - holdout_prediction
        # Average predictions over the repeated folds (each movie is predicted 3 times).
        fold_predictions = np.zeros(len(target))
        fold_counts = np.zeros(len(target))
        for train_index, test_index in cv.split(features):
            fitted = clone(model).fit(features[train_index], target[train_index])
            fold_predictions[test_index] += fitted.predict(features[test_index])
            fold_counts[test_index] += 1
        out_of_fold[name] = fold_predictions / fold_counts
        report[name] = {
            "holdout": dollar_metrics(preview[is_test], weekend[is_test], holdout_prediction),
            "cross_validation": dollar_metrics(preview, weekend, out_of_fold[name]),
        }
    return report, out_of_fold, holdout_residuals


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--features", choices=[BASE_FEATURE_SET, TMDB_FEATURE_SET], default=BASE_FEATURE_SET)
    args = parser.parse_args()

    movies = load_movies(args.features)
    features, target, feature_names = build_matrix(movies, args.features)
    models = candidate_models()
    report, out_of_fold, holdout_residuals = evaluate(models, features, target, movies)

    # Pick the model that does best on recent releases (what the app predicts), CV as tiebreak.
    best_name = min(
        models,
        key=lambda name: (
            report[name]["holdout"]["median_abs_pct_error"],
            report[name]["cross_validation"]["median_abs_pct_error"],
        ),
    )
    final_model = clone(models[best_name]).fit(features, target)
    # The range shown in the app comes from errors on recent movies, which are more
    # representative of today's preview patterns than errors on 2010-era releases.
    residuals = holdout_residuals[best_name]
    low_q, high_q = (float(np.quantile(residuals, q)) for q in INTERVAL_QUANTILES)

    MODEL_DIR.mkdir(exist_ok=True)
    trained_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    version = f"{args.features}-{best_name}-{trained_at[:10]}"
    bundle = {
        "model": final_model,
        "model_name": best_name,
        "version": version,
        "feature_set": args.features,
        "feature_names": feature_names,
        "interval_log_residuals": {"low": low_q, "high": high_q, "quantiles": list(INTERVAL_QUANTILES)},
        "trained_at": trained_at,
        "training_rows": int(len(target)),
        "sklearn_version": sklearn.__version__,
    }
    joblib.dump(bundle, MODEL_DIR / "weekend_model.joblib")

    metrics = {
        "version": version,
        "selected_model": best_name,
        "feature_set": args.features,
        "training_rows": int(len(target)),
        "sklearn_version": sklearn.__version__,
        "holdout_definition": f"trained on releases before {TEST_FROM_YEAR}, tested on {TEST_FROM_YEAR}+",
        "interval_80pct_adjustment_range": [round(math.exp(low_q), 3), round(math.exp(high_q), 3)],
        "models": report,
    }
    if hasattr(final_model, "feature_importances_"):
        importances = sorted(zip(feature_names, final_model.feature_importances_), key=lambda item: -item[1])
        metrics["top_features"] = {name: round(float(value), 4) for name, value in importances[:15]}
    (MODEL_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))

    print(f"Rows: {len(target)}  Features: {len(feature_names)}  Feature set: {args.features}")
    print(f"{'model':<20}{'holdout med%':>14}{'holdout ±20%':>14}{'CV med%':>10}{'CV ±20%':>10}")
    for name, result in report.items():
        print(
            f"{name:<20}{result['holdout']['median_abs_pct_error']:>14}{result['holdout']['within_20_pct']:>14}"
            f"{result['cross_validation']['median_abs_pct_error']:>10}{result['cross_validation']['within_20_pct']:>10}"
        )
    print(f"\nSelected: {best_name}  ->  saved {MODEL_DIR / 'weekend_model.joblib'}")
    print(f"80% range shown in the app: prediction ×{math.exp(low_q):.2f} to ×{math.exp(high_q):.2f}")


if __name__ == "__main__":
    main()
