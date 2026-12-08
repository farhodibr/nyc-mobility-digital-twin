"""Historical average baselines for hourly forecasts."""

import numpy as np
import pandas as pd


def fit_hourly_baseline(training_data, target_column):
    """Learn zone, weekday, and hour averages from a DuckDB relation.

    The caller selects the training period and supplies the target in the
    desired output units. Missing targets are excluded from all averages.
    """
    quoted_target = '"' + target_column.replace('"', '""') + '"'
    training = training_data.query(
        "training",
        f"""
        SELECT location_id, dayofweek(hour) AS weekday,
               hour(hour) AS hour_of_day, {quoted_target} AS target
        FROM training
        WHERE {quoted_target} IS NOT NULL
        """,
    )
    city_average = training.aggregate("avg(target)").fetchone()[0]
    if city_average is None or not np.isfinite(city_average):
        raise ValueError("Training data must contain finite observed targets.")

    typical = training.aggregate(
        "location_id, weekday, hour_of_day, avg(target) AS predicted_value",
        "location_id, weekday, hour_of_day",
    ).df()
    zones = training.aggregate(
        "location_id, avg(target) AS zone_average", "location_id"
    ).df()
    return {
        "typical": typical,
        "zones": zones,
        "city_average": float(city_average),
    }


def predict_hourly_baseline(baseline, forecast_rows):
    """Predict from hour and location_id without needing future targets.

    Return one row per supplied row in the same order, including duplicates.
    Unseen combinations use the zone average, then the citywide average.
    """
    predictions = forecast_rows[["hour", "location_id"]].copy()
    hours = pd.to_datetime(predictions["hour"])
    if hours.isna().any() or predictions["location_id"].isna().any():
        raise ValueError("Forecast rows must have an hour and location_id.")

    # Match DuckDB's Sunday=0 weekday convention.
    predictions["weekday"] = (hours.dt.dayofweek + 1) % 7
    predictions["hour_of_day"] = hours.dt.hour
    predictions = predictions.merge(
        baseline["typical"],
        on=["location_id", "weekday", "hour_of_day"],
        how="left",
        sort=False,
        validate="many_to_one",
    ).merge(
        baseline["zones"],
        on="location_id",
        how="left",
        sort=False,
        validate="many_to_one",
    )
    predictions["predicted_value"] = (
        predictions["predicted_value"]
        .fillna(predictions["zone_average"])
        .fillna(baseline["city_average"])
    )
    predictions["citywide_value"] = baseline["city_average"]
    return predictions[
        ["hour", "location_id", "predicted_value", "citywide_value"]
    ]
