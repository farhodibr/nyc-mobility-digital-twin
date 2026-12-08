"""Checks for wait and fare targets, lags and the trips-weighted error."""

from pathlib import Path

import duckdb
import pandas as pd
import pytest

from ride_demand.modeling import wait_price as wp


def write_zone_hours(path: Path) -> Path:
    hours = pd.date_range("2026-01-01", periods=24 * 10, freq="h")
    frame = pd.DataFrame(
        {
            "hour": hours,
            "location_id": 161,
            "trips": 10,
            "wait_trips": 10,
            "wait_mean_seconds": 300.0,
            "wait_median_seconds": [float(60 * (i % 24)) for i in range(len(hours))],
            "wait_p90_seconds": 600.0,
            "price_trips": 10,
            "fare_total": 100.0,
            "miles_total": 20.0,
            "minutes_total": 50.0,
        }
    )
    # A quiet hour should not produce targets.
    frame.loc[5, ["trips", "wait_trips", "price_trips"]] = 2
    frame.to_parquet(path)
    return path


@pytest.fixture
def con(tmp_path: Path) -> duckdb.DuckDBPyConnection:
    connection = duckdb.connect()
    wp.create_zone_hour_targets(connection, str(write_zone_hours(tmp_path / "zh.parquet")))
    wp.create_lagged_features(connection)
    return connection


def test_targets_need_enough_trips(con: duckdb.DuckDBPyConnection) -> None:
    quiet, busy = con.execute(
        "SELECT wait_median_minutes, fare_per_mile FROM zone_hour_targets "
        "WHERE hour IN ('2026-01-01 05:00', '2026-01-01 06:00') ORDER BY hour"
    ).fetchall()
    assert quiet == (None, None)
    assert busy == (6.0, 5.0)


def test_lags_use_exact_earlier_hours(con: duckdb.DuckDBPyConnection) -> None:
    row = con.execute(
        "SELECT wait_median_minutes_lag_24, wait_median_minutes_lag_168, "
        "wait_median_minutes_lag_336, fare_per_mile_level_7d "
        "FROM zone_hour_lagged WHERE hour = TIMESTAMP '2026-01-08 07:00'"
    ).fetchone()
    assert row[0] == 7.0 and row[1] == 7.0
    assert row[2] is None  # two weeks earlier is before the data starts
    assert row[3] == pytest.approx(5.0)


def test_level_ends_one_day_before_target(con: duckdb.DuckDBPyConnection) -> None:
    # The first 24 hours have no trailing level because the window ends a day earlier.
    early = con.execute(
        "SELECT count(*) FROM zone_hour_lagged "
        "WHERE hour < TIMESTAMP '2026-01-02' AND fare_per_mile_level_7d IS NOT NULL"
    ).fetchone()[0]
    assert early == 0


def test_feature_names_are_unique() -> None:
    names = wp.feature_names()
    assert len(names) == len(set(names))
    assert set(wp.CATEGORICAL_FEATURES) <= set(names)


def test_weighted_mae_counts_trips() -> None:
    assert wp.weighted_mae([1.0, 3.0], [2.0, 3.0], [3.0, 1.0]) == pytest.approx(0.75)
    with pytest.raises(ValueError):
        wp.weighted_mae([1.0], [1.0], [0.0])
