"""Calibrate and evaluate prediction intervals for nonnegative forecasts."""

import math
from fractions import Fraction

import numpy as np
import pandas as pd

GROUPS = ["target", "horizon", "model_version"]
KEYS = ["issued_at_utc", "zone_id", *GROUPS]


def validate_forecasts(rows: pd.DataFrame) -> None:
    if rows.empty or rows[KEYS].isna().any().any() or rows.duplicated(KEYS).any():
        raise ValueError("Forecasts must contain unique, nonmissing forecast keys.")
    prediction = rows["prediction"].to_numpy(dtype=float, na_value=np.nan)
    if not (np.isfinite(prediction) & (prediction >= 0)).all():
        raise ValueError("Predictions must be finite and nonnegative.")


def calibrate(rows: pd.DataFrame, coverage: float = 0.90) -> pd.DataFrame:
    """Fit one absolute-error radius per target, horizon, and model version."""
    if not 0 < coverage < 1:
        raise ValueError("Coverage must be between zero and one.")
    validate_forecasts(rows)
    observed = rows.dropna(subset=["actual"]).copy()
    if not np.isfinite(observed["actual"]).all() or (observed["actual"] < 0).any():
        raise ValueError("Observed outcomes must be finite and nonnegative.")
    observed["absolute_error"] = (observed["prediction"] - observed["actual"]).abs()
    records = []
    for (target, horizon, version), group in observed.groupby(GROUPS, observed=True):
        n = len(group)
        rank = math.ceil((n + 1) * Fraction(str(coverage)))
        if rank <= n:
            records.append({
                "target": target,
                "horizon": horizon,
                "model_version": version,
                "radius": np.partition(group["absolute_error"].to_numpy(), rank - 1)[rank - 1],
                "calibration_count": n,
                "nominal_coverage": coverage,
            })
    columns = [*GROUPS, "radius", "calibration_count", "nominal_coverage"]
    return pd.DataFrame(records, columns=columns)


def apply_intervals(forecasts: pd.DataFrame, calibration: pd.DataFrame) -> pd.DataFrame:
    """Attach the bounds for the matching model, or leave them missing."""
    validate_forecasts(forecasts)
    result = forecasts.merge(calibration, on=GROUPS, how="left", validate="many_to_one")
    result["lower"] = (result["prediction"] - result["radius"]).clip(lower=0)
    result["upper"] = result["prediction"] + result["radius"]
    return result


def evaluate_holdout(
    calibration_rows: pd.DataFrame,
    evaluation_rows: pd.DataFrame,
    coverage: float = 0.90,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Evaluate past-calibrated intervals over a later block of forecast origins."""
    if calibration_rows.empty or evaluation_rows.empty:
        raise ValueError("Calibration and evaluation each require forecast rows.")
    last_label = pd.to_datetime(calibration_rows["target_at_utc"], utc=True, errors="raise")
    first_issue = pd.to_datetime(evaluation_rows["issued_at_utc"], utc=True, errors="raise")
    if last_label.isna().any() or first_issue.isna().any() or last_label.max() >= first_issue.min():
        raise ValueError("Calibration target times must precede every evaluation issue time.")
    result = apply_intervals(evaluation_rows, calibrate(calibration_rows, coverage))
    actual = result["actual"]
    if not np.isfinite(actual.dropna()).all() or (actual.dropna() < 0).any():
        raise ValueError("Observed outcomes must be finite and nonnegative.")
    scored = result["lower"].notna() & actual.notna()
    result["inside"] = actual.between(result["lower"], result["upper"]).astype("boolean")
    result.loc[~scored, "inside"] = pd.NA
    result["width"] = result["upper"] - result["lower"]
    metrics = result.groupby([*GROUPS, "zone_id"], observed=True).agg(
        forecasts=("prediction", "size"),
        scored=("inside", "count"),
        coverage=("inside", "mean"),
        mean_width=("width", "mean"),
    )
    return result, metrics.reset_index()
