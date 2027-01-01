"""Opening-weekend box office estimation.

The trained model (see ml/train.py) predicts the weekend ÷ preview multiplier
from preview gross, release timing, preview start time, distributor and TMDB
details. If no model file is available, the fixed 8× baseline is used instead.
"""

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from backend.services.model_features import MovieFeatureInput, build_features

PREVIEW_TO_WEEKEND_MULTIPLIER = 8
BASELINE_VERSION = "baseline-8x"
DEFAULT_MODEL_PATH = Path(__file__).resolve().parents[2] / "ml" / "models" / "weekend_model.joblib"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WeekendEstimate:
    estimated_weekend_gross_usd: int
    low_estimate_usd: Optional[int]
    high_estimate_usd: Optional[int]
    multiplier: float
    model_version: str
    uses_tmdb_features: bool


def estimate_weekend_gross(preview_gross_usd: float) -> int:
    """Baseline: the 3-day opening weekend as a fixed multiple of the preview gross."""
    return round(preview_gross_usd * PREVIEW_TO_WEEKEND_MULTIPLIER)


class WeekendModel:
    """Wraps the saved model bundle; falls back to the 8× baseline when there is none."""

    def __init__(self, bundle: Optional[dict] = None) -> None:
        self._bundle = bundle

    @classmethod
    def load(cls, model_path: Path = DEFAULT_MODEL_PATH) -> "WeekendModel":
        if not model_path.exists():
            logger.warning("No model at %s; using the 8x baseline.", model_path)
            return cls(None)
        import joblib  # imported lazily so the baseline works without ML packages

        return cls(joblib.load(model_path))

    @property
    def is_loaded(self) -> bool:
        return self._bundle is not None

    @property
    def version(self) -> str:
        return self._bundle["version"] if self._bundle else BASELINE_VERSION

    @property
    def uses_tmdb_features(self) -> bool:
        return bool(self._bundle) and self._bundle["feature_set"] == "tmdb"

    def predict(self, movie: MovieFeatureInput) -> WeekendEstimate:
        if not self._bundle:
            return WeekendEstimate(
                estimated_weekend_gross_usd=estimate_weekend_gross(movie.preview_gross_usd),
                low_estimate_usd=None,
                high_estimate_usd=None,
                multiplier=float(PREVIEW_TO_WEEKEND_MULTIPLIER),
                model_version=BASELINE_VERSION,
                uses_tmdb_features=False,
            )

        features = build_features(movie, self._bundle["feature_set"])
        feature_row = [[features[name] for name in self._bundle["feature_names"]]]
        log_multiplier = float(self._bundle["model"].predict(feature_row)[0])
        interval = self._bundle["interval_log_residuals"]
        preview = movie.preview_gross_usd
        return WeekendEstimate(
            estimated_weekend_gross_usd=round(preview * math.exp(log_multiplier)),
            low_estimate_usd=round(preview * math.exp(log_multiplier + interval["low"])),
            high_estimate_usd=round(preview * math.exp(log_multiplier + interval["high"])),
            multiplier=round(math.exp(log_multiplier), 2),
            model_version=self.version,
            uses_tmdb_features=self.uses_tmdb_features,
        )
