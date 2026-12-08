"""Build hourly wait and fare targets for every pickup zone.

Each row is one pickup zone and one local pickup hour. Waits follow the same
cleaning rule as the data engineering notebook (0 to 3600 seconds from request
to pickup). Fares are summed so fare per mile and fare per minute can be taken
as ratios of totals instead of averages of short-trip ratios.

Example:
    python scripts/build_zone_hour_wait_price.py --bronze-dir ../data/bronze
"""

import argparse
from pathlib import Path

import duckdb

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data/gold/zone_hour_wait_price.parquet"

HOURLY_QUERY = """
WITH trips AS (
    SELECT
        date_trunc('hour', pickup_datetime) AS hour,
        PULocationID AS location_id,
        epoch(pickup_datetime - request_datetime) AS wait_seconds,
        base_passenger_fare,
        trip_miles,
        trip_time,
        -- A trip counts toward price only if its fare, distance and duration are plausible.
        base_passenger_fare > 0 AND base_passenger_fare < 1000
            AND trip_miles >= 0.1 AND trip_miles <= 100
            AND trip_time >= 60 AND trip_time <= 14400
            AND coalesce(shared_match_flag, 'N') <> 'Y' AS valid_price
    FROM read_parquet($path)
    WHERE PULocationID BETWEEN 1 AND 263
      AND pickup_datetime >= CAST($month_start AS TIMESTAMP)
      AND pickup_datetime < CAST($month_start AS TIMESTAMP) + INTERVAL 1 MONTH
)
SELECT
    hour,
    location_id,
    count(*) AS trips,
    count(wait_seconds) FILTER (WHERE wait_seconds BETWEEN 0 AND 3600) AS wait_trips,
    avg(wait_seconds) FILTER (WHERE wait_seconds BETWEEN 0 AND 3600) AS wait_mean_seconds,
    median(wait_seconds) FILTER (WHERE wait_seconds BETWEEN 0 AND 3600) AS wait_median_seconds,
    quantile_cont(wait_seconds, 0.9) FILTER (WHERE wait_seconds BETWEEN 0 AND 3600)
        AS wait_p90_seconds,
    count(*) FILTER (WHERE valid_price) AS price_trips,
    sum(base_passenger_fare) FILTER (WHERE valid_price) AS fare_total,
    sum(trip_miles) FILTER (WHERE valid_price) AS miles_total,
    sum(trip_time) FILTER (WHERE valid_price) / 60.0 AS minutes_total
FROM trips
GROUP BY hour, location_id
"""


def month_starts(first: str, last: str) -> list[str]:
    """Return YYYY-MM strings from first to last, inclusive."""
    year, month = map(int, first.split("-"))
    end = tuple(map(int, last.split("-")))
    months = []
    while (year, month) <= end:
        months.append(f"{year:04d}-{month:02d}")
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--bronze-dir",
        type=Path,
        action="append",
        help="Folder with fhvhv_tripdata_YYYY-MM.parquet files. Repeat to search several.",
    )
    parser.add_argument("--first-month", default="2024-07")
    parser.add_argument("--last-month", default="2026-07")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--memory-limit", default="12GB")
    args = parser.parse_args()
    args.bronze_dir = args.bronze_dir or [PROJECT_ROOT / "data/bronze"]

    months = month_starts(args.first_month, args.last_month)
    paths = {}
    for month in months:
        candidates = [d / f"fhvhv_tripdata_{month}.parquet" for d in args.bronze_dir]
        paths[month] = next((p for p in candidates if p.is_file()), None)
    missing = [month for month, path in paths.items() if path is None]
    if missing:
        raise FileNotFoundError(f"Missing trip files for: {', '.join(missing)}")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    partial = args.output.with_suffix(".parquet.part")
    con = duckdb.connect()
    con.execute(f"SET memory_limit='{args.memory_limit}'")
    con.execute("SET preserve_insertion_order=false")

    for index, month in enumerate(months):
        path = paths[month]
        monthly = con.sql(
            HOURLY_QUERY,
            params={"path": str(path), "month_start": f"{month}-01"},
        )
        if index == 0:
            monthly.create("zone_hour")
        else:
            monthly.insert_into("zone_hour")
        print(f"{month}: done", flush=True)

    summary = con.execute(
        """
        SELECT count(*), sum(trips), min(hour), max(hour),
               count(*) FILTER (WHERE wait_trips = 0),
               count(*) FILTER (WHERE price_trips = 0)
        FROM zone_hour
        """
    ).fetchone()
    con.execute(
        f"COPY (SELECT * FROM zone_hour ORDER BY hour, location_id) "
        f"TO '{partial.as_posix()}' (FORMAT parquet, COMPRESSION zstd)"
    )
    con.close()
    partial.replace(args.output)

    rows, trips, first_hour, last_hour, no_wait, no_price = summary
    print(f"Saved {rows:,} zone-hours covering {trips:,} trips to {args.output}")
    print(f"Hours from {first_hour} to {last_hour}")
    print(f"Zone-hours without a usable wait: {no_wait:,}; without a usable fare: {no_price:,}")


if __name__ == "__main__":
    main()
