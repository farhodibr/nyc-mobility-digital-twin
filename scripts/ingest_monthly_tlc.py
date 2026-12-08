"""Download and validate one month of high-volume TLC trip records."""

import argparse
import calendar
import hashlib
import json
import shutil
import tempfile
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen

import duckdb

SOURCE = "https://d37ci6vzurychx.cloudfront.net/trip-data"
REQUIRED = {
    "pickup_datetime", "pulocationid", "request_datetime",
    "base_passenger_fare", "trip_miles", "trip_time", "shared_match_flag",
}


def validate(file: Path, start: date, end: date) -> dict[str, int]:
    with duckdb.connect() as con:
        relation = con.read_parquet(str(file))
        missing = REQUIRED - {name.lower() for name in relation.columns}
        if missing:
            raise ValueError(f"Missing TLC columns: {', '.join(sorted(missing))}")
        counts = con.execute(
            """
            SELECT count(*),
                   count(*) FILTER (WHERE pickup_datetime >= ? AND pickup_datetime < ?),
                   count(DISTINCT CAST(pickup_datetime AS DATE)) FILTER (
                       WHERE pickup_datetime >= ? AND pickup_datetime < ?
                   )
            FROM read_parquet(?)
            """,
            [start, end, start, end, str(file)],
        ).fetchone()
    assert counts is not None
    rows, in_month, days = counts
    expected_days = calendar.monthrange(start.year, start.month)[1]
    if days != expected_days:
        raise ValueError(f"Expected {expected_days} pickup dates in {start:%Y-%m}, got {days}")
    return {"rows": rows, "in_month_rows": in_month, "days": days}


def acquire(month: str, directory: Path) -> dict[str, str | int]:
    start = date.fromisoformat(f"{month}-01")
    end = date.fromordinal(start.toordinal() + calendar.monthrange(start.year, start.month)[1])
    if month != start.strftime("%Y-%m"):
        raise ValueError("Month must use YYYY-MM")
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / f"fhvhv_tripdata_{month}.parquet"
    url = f"{SOURCE}/{target.name}"
    source_headers = {}
    if target.exists():
        counts = validate(target, start, end)
    else:
        request = Request(url, headers={"User-Agent": "NYC-Capstone-Data-Download/1.0"})
        with tempfile.TemporaryDirectory(dir=directory) as staging:
            partial = Path(staging) / target.name
            with urlopen(request, timeout=90) as response, partial.open("wb") as output:
                expected = response.headers.get("Content-Length")
                for name in ("ETag", "Last-Modified"):
                    if value := response.headers.get(name):
                        source_headers[name] = value
                shutil.copyfileobj(response, output, length=4 * 1024 * 1024)
            if expected and partial.stat().st_size != int(expected):
                raise ValueError(f"Incomplete response for {month}")
            counts = validate(partial, start, end)
            try:
                target.hardlink_to(partial)
            except FileExistsError:
                counts = validate(target, start, end)
                source_headers.clear()
    with target.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    return {
        "month": month,
        "source": url,
        "file": target.name,
        "bytes": target.stat().st_size,
        "sha256": digest,
        **source_headers,
        **counts,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("month", help="TLC release month in YYYY-MM format")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(acquire(args.month, args.output_dir), indent=2))


if __name__ == "__main__":
    main()
