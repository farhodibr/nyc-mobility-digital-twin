"""Features and targets for hourly wait and fare forecasts.

The forecast rows come from the production feature table, so every wait or
fare forecast uses the same origins, horizons, archived weather and event flags
as the pickup model. Every new feature describes hours that ended at least a
day before the target hour, which is earlier than the 7-hour availability rule.
"""

from dataclasses import dataclass
from typing import Final

import duckdb
import numpy as np
import numpy.typing as npt

MIN_TRIPS: Final = 5
LAG_HOURS: Final = (24, 168, 336)
LEVEL_WINDOW_HOURS: Final = 168


@dataclass(frozen=True)
class Target:
    """One hourly outcome and the columns that describe it."""

    name: str
    label: str
    unit: str
    weight_column: str


TARGETS: Final = (
    Target("wait_median_minutes", "Median wait", "minutes", "wait_trips"),
    Target("fare_per_mile", "Base fare per mile", "dollars per mile", "price_trips"),
    Target("fare_per_minute", "Base fare per minute", "dollars per minute", "price_trips"),
)

BASE_FEATURES: Final = (
    "day_of_week",
    "forecast_horizon",
    "forecast_precipitation_in",
    "forecast_rain_in",
    "forecast_snowfall_in",
    "forecast_temperature_f",
    "forecast_wind_speed_mph",
    "hour_of_day",
    "is_concert_window",
    "is_holiday",
    "is_post_game_demand",
    "is_unofficial_holiday",
    "is_weekday_rush_hour",
    "is_weekend",
    "is_weekend_night",
    "is_wide_concert_window",
    "location_id",
    "month",
    "pickup_lag_168",
    "pickup_lag_24",
    "pickup_lag_336",
    "zone_latitude",
    "zone_longitude",
)

CATEGORICAL_FEATURES: Final = ("day_of_week", "forecast_horizon", "hour_of_day", "location_id")


def lag_feature_names(target: str) -> tuple[str, ...]:
    """Return the lag and trailing-level columns built for one target."""
    return (*(f"{target}_lag_{lag}" for lag in LAG_HOURS), f"{target}_level_7d")


def feature_names() -> tuple[str, ...]:
    """Return every model input, shared by the three targets."""
    lagged = tuple(name for target in TARGETS for name in lag_feature_names(target.name))
    return (*BASE_FEATURES, *lagged, "trips_lag_168")


def create_zone_hour_targets(con: duckdb.DuckDBPyConnection, wait_price_path: str) -> None:
    """Create the `zone_hour_targets` table from the zone-hour wait and fare table.

    A target is missing when fewer than MIN_TRIPS trips describe it, because a
    median of two waits or the fare of one trip is mostly noise.
    """
    quoted_path = "'" + wait_price_path.replace("'", "''") + "'"
    con.execute(
        f"""
        CREATE OR REPLACE TABLE zone_hour_targets AS
        SELECT
            hour,
            CAST(location_id AS SMALLINT) AS location_id,
            trips,
            wait_trips,
            price_trips,
            CASE WHEN wait_trips >= {MIN_TRIPS} THEN wait_median_seconds / 60.0 END
                AS wait_median_minutes,
            CASE WHEN price_trips >= {MIN_TRIPS} THEN fare_total / miles_total END
                AS fare_per_mile,
            CASE WHEN price_trips >= {MIN_TRIPS} THEN fare_total / minutes_total END
                AS fare_per_minute,
            wait_median_seconds * wait_trips AS wait_seconds_weighted,
            fare_total,
            miles_total,
            minutes_total
        FROM read_parquet({quoted_path})
        """
    )


def create_lagged_features(con: duckdb.DuckDBPyConnection) -> None:
    """Create `zone_hour_lagged`: one row per zone-hour with lags and trailing levels.

    Lags are joined on exact clock hours, so an hour with no trips leaves a
    missing lag instead of shifting to the wrong hour. The trailing level covers
    the 168 hours that end 24 hours before the target hour and weights each hour
    by its trips.
    """
    window_end = 24
    window_start = window_end + LEVEL_WINDOW_HOURS - 1
    lag_columns: list[str] = []
    lag_joins: list[str] = []
    for lag in LAG_HOURS:
        alias = f"lag_{lag}"
        lag_joins.append(
            f"LEFT JOIN zone_hour_targets {alias} ON {alias}.location_id = grid.location_id "
            f"AND {alias}.hour = grid.hour - INTERVAL {lag} HOUR"
        )
        lag_columns.extend(
            f"{alias}.{target.name} AS {target.name}_lag_{lag}" for target in TARGETS
        )
    lag_columns.append("lag_168.trips AS trips_lag_168")

    con.execute(
        f"""
        CREATE OR REPLACE TABLE zone_hour_levels AS
        WITH rolling AS (
            SELECT
                hour,
                location_id,
                sum(wait_seconds_weighted) OVER w AS wait_weighted_sum,
                sum(CASE WHEN wait_seconds_weighted IS NOT NULL THEN wait_trips END) OVER w
                    AS wait_trip_sum,
                sum(fare_total) OVER w AS fare_sum,
                sum(miles_total) OVER w AS miles_sum,
                sum(minutes_total) OVER w AS minutes_sum
            FROM zone_hour_targets
            WINDOW w AS (
                PARTITION BY location_id ORDER BY hour
                RANGE BETWEEN INTERVAL {window_start} HOUR PRECEDING
                          AND INTERVAL {window_end} HOUR PRECEDING
            )
        )
        SELECT
            hour,
            location_id,
            wait_weighted_sum / nullif(wait_trip_sum, 0) / 60.0 AS wait_median_minutes_level_7d,
            fare_sum / nullif(miles_sum, 0) AS fare_per_mile_level_7d,
            fare_sum / nullif(minutes_sum, 0) AS fare_per_minute_level_7d
        FROM rolling
        """
    )
    con.execute(
        f"""
        CREATE OR REPLACE TABLE zone_hour_lagged AS
        SELECT
            grid.hour,
            grid.location_id,
            {", ".join(lag_columns)},
            levels.wait_median_minutes_level_7d,
            levels.fare_per_mile_level_7d,
            levels.fare_per_minute_level_7d
        FROM (SELECT DISTINCT hour, location_id FROM zone_hour_targets) grid
        {" ".join(lag_joins)}
        LEFT JOIN zone_hour_levels levels
            ON levels.location_id = grid.location_id AND levels.hour = grid.hour
        """
    )


def model_rows_query(features_sql: str) -> str:
    """Join forecast rows to targets and lagged features.

    `features_sql` must return the production feature columns, including
    `forecast_origin_utc`, `target_hour_local` and the base features. Targets
    are left joined, so forecast rows remain even when an outcome is missing.
    """
    base = ", ".join(f"f.{name}" for name in BASE_FEATURES if name != "month")
    lagged = ", ".join(
        f"lagged.{name}" for target in TARGETS for name in lag_feature_names(target.name)
    )
    targets = ", ".join(f"t.{target.name}" for target in TARGETS)
    return f"""
        SELECT
            f.forecast_origin_utc,
            f.target_hour_local,
            CAST(f.month AS TINYINT) AS month,
            {base},
            {lagged},
            lagged.trips_lag_168,
            {targets},
            coalesce(t.trips, 0) AS trips,
            coalesce(t.wait_trips, 0) AS wait_trips,
            coalesce(t.price_trips, 0) AS price_trips
        FROM ({features_sql}) f
        LEFT JOIN zone_hour_lagged lagged
            ON lagged.location_id = f.location_id AND lagged.hour = f.target_hour_local
        LEFT JOIN zone_hour_targets t
            ON t.location_id = f.location_id AND t.hour = f.target_hour_local
    """


def weighted_mae(
    actual: npt.ArrayLike, prediction: npt.ArrayLike, weight: npt.ArrayLike
) -> float:
    """Mean absolute error where each zone-hour counts by its trips."""
    actual_array = np.asarray(actual, dtype=np.float64)
    prediction_array = np.asarray(prediction, dtype=np.float64)
    weight_array = np.asarray(weight, dtype=np.float64)
    if not (actual_array.shape == prediction_array.shape == weight_array.shape):
        raise ValueError("Actual values, predictions and weights must be aligned.")
    if (weight_array < 0).any() or weight_array.sum() == 0:
        raise ValueError("Weights must be nonnegative and not all zero.")
    return float(np.average(np.abs(prediction_array - actual_array), weights=weight_array))
