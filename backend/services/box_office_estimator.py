"""Weekend box office estimation.

This is the baseline the prediction model will replace: the opening weekend
is assumed to be a fixed multiple of the Thursday preview gross.
"""

PREVIEW_TO_WEEKEND_MULTIPLIER = 8


def estimate_weekend_gross(preview_gross_usd: float) -> int:
    """Return the estimated 3-day opening weekend gross, rounded to whole dollars."""
    return round(preview_gross_usd * PREVIEW_TO_WEEKEND_MULTIPLIER)
