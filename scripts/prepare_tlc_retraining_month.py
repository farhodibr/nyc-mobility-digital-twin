"""Prepare a monthly training partition from TLC actuals and archived forecast inputs."""

import argparse
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import duckdb

from build_zone_hour_wait_price import HOURLY_QUERY
from ingest_monthly_tlc import validate

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ride_demand.modeling import wait_price


def prepare(month: str, trips: Path, features: Path, output: Path) -> dict:
    start = date.fromisoformat(f"{month}-01")
    end = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    counts = validate(trips, start, end)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as stage, duckdb.connect() as con:
        con.execute("SET TimeZone='UTC'; SET threads=4")
        con.read_parquet(str(features), hive_partitioning=False).create_view("forecast_inputs")
        con.sql(HOURLY_QUERY, params={"path": str(trips), "month_start": start}).create("hourly")
        keys = "location_id, forecast_origin_utc, forecast_horizon"
        predictors = [name for name in wait_price.BASE_FEATURES if not name.startswith("pickup_lag_")]
        weather_metadata = [
            "is_fallback_weather_run", "selected_run_age_hours",
            *(f"{name}_forecast_available" for name in
              ("precipitation", "rain", "snowfall", "temperature", "wind")),
        ]
        context = list(dict.fromkeys([*keys.split(", "), "target_hour_local", "target_hour_utc",
                                      *predictors, *weather_metadata]))
        missing = set(context) - set(con.table("forecast_inputs").columns)
        if missing:
            raise ValueError(f"Missing forecast inputs: {', '.join(sorted(missing))}")
        projection = ", ".join('f."' + name.replace('"', '""') + '"' for name in context)
        con.execute(
            f"""
            CREATE TEMP TABLE training AS
            SELECT {projection}, coalesce(t.trips, 0) AS total_pickups,
                   coalesce(t.wait_trips, 0) AS wait_trips,
                   coalesce(t.price_trips, 0) AS price_trips,
                   CASE WHEN t.wait_trips >= {wait_price.MIN_TRIPS}
                        THEN t.wait_median_seconds / 60.0 END AS wait_median_minutes,
                   CASE WHEN t.price_trips >= {wait_price.MIN_TRIPS}
                        THEN t.fare_total / nullif(t.miles_total, 0) END AS fare_per_mile,
                   CASE WHEN t.price_trips >= {wait_price.MIN_TRIPS}
                        THEN t.fare_total / nullif(t.minutes_total, 0) END AS fare_per_minute
            FROM forecast_inputs f
            LEFT JOIN hourly t ON f.location_id = t.location_id AND f.target_hour_local = t.hour
            WHERE f.location_id BETWEEN 2 AND 263 AND f.forecast_horizon BETWEEN 1 AND 6
              AND timezone('America/New_York', f.forecast_origin_utc) >= ?
              AND timezone('America/New_York', f.target_hour_utc) < ?
              AND f.target_hour_utc > f.forecast_origin_utc
            """,
            [start, end],
        )
        rows, waits, miles, minutes = con.execute(
            "SELECT count(*), count(wait_median_minutes), count(fare_per_mile), "
            "count(fare_per_minute) FROM training"
        ).fetchone()
        if not min(rows, waits, miles, minutes) or con.execute(
            f"SELECT 1 FROM training GROUP BY {keys} HAVING count(*) > 1 LIMIT 1"
        ).fetchone():
            raise ValueError("Training rows or labels are missing, or the forecast keys are duplicated")
        partial = Path(stage) / output.name
        con.sql(f"SELECT * FROM training ORDER BY {keys}").write_parquet(str(partial), compression="zstd")
        partial.replace(output)
    return {"month": month, "source_trips": counts["in_month_rows"], "pickup_rows": rows,
            "wait_rows": waits, "fare_per_mile_rows": miles, "fare_per_minute_rows": minutes,
            "output": str(output)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("month")
    parser.add_argument("--trips", type=Path, required=True)
    parser.add_argument("--features", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.month, args.trips, args.features, args.output), indent=2))


if __name__ == "__main__":
    main()
