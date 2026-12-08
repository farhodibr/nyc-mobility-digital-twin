"""Collect the two raw archives used by the subway disruption research notebook."""

import argparse
import json
import shutil
import tarfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry


ALERT_URL = "https://data.ny.gov/resource/7kct-peq7.json"
TRAIN_URL = "https://subwaydata.nyc/data/subwaydatanyc_{day}_csv.tar.xz"
PAGE_SIZE = 50_000


def collect_alerts(session, root, month, refresh):
    start = date.fromisoformat(f"{month}-01")
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    path = root / "mta_service_alerts" / f"mta_subway_service_alerts_{start:%Y_%m}.json"
    if path.exists() and not refresh:
        cached = json.loads(path.read_text(encoding="utf-8"))
        if cached["record_count"] != len(cached["records"]):
            raise ValueError(f"Invalid record count in {path}")
        fetched = datetime.fromisoformat(cached["fetched_at_utc"])
        cached_dates = {date.fromisoformat(record["date"][:10]) for record in cached["records"]}
        if fetched.date() >= end + timedelta(days=3) and end - timedelta(days=1) in cached_dates:
            return {"path": str(path), "status": "cached", "updates": cached["record_count"],
                    "days_with_alerts": len(cached_dates)}

    records = []
    while True:
        response = session.get(ALERT_URL, timeout=120, params={
            "$where": f"agency = 'NYCT Subway' AND date >= '{start}T00:00:00.000' "
                      f"AND date < '{end}T00:00:00.000'",
            "$order": "date, event_id, update_number, alert_id",
            "$limit": PAGE_SIZE,
            "$offset": len(records),
        })
        response.raise_for_status()
        page = response.json()
        records.extend(page)
        if len(page) < PAGE_SIZE:
            break
    if not records:
        return {"month": month, "status": "no_alerts_at_source"}
    if len({r["alert_id"] for r in records}) != len(records):
        raise ValueError(f"Duplicate alert IDs in {month}")
    fetched = datetime.now(timezone.utc)
    payload = {"source_url": ALERT_URL, "dataset_id": "7kct-peq7",
               "fetched_at_utc": fetched.isoformat(), "record_count": len(records), "records": records}
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / path.name
        staged.write_text(json.dumps(payload), encoding="utf-8")
        staged.replace(path)
    recorded_dates = {date.fromisoformat(record["date"][:10]) for record in records}
    return {"path": str(path), "status": "collected", "updates": len(records),
            "days_with_alerts": len(recorded_dates), "latest_alert_day_utc": max(recorded_dates).isoformat(),
            "possibly_incomplete": (fetched.date() < end + timedelta(days=3)
                                    or end - timedelta(days=1) not in recorded_dates)}


def validate_train_archive(path):
    with tarfile.open(path, "r:xz") as archive:
        names = [member.name for member in archive if member.isfile()]
    for table in ("trips", "stop_times"):
        if sum(name.endswith(f"_{table}.csv") for name in names) != 1:
            raise ValueError(f"{path.name} lacks one unique {table} table")


def collect_train_day(session, root, day):
    path = root / "subwaydata_nyc" / f"subwaydatanyc_{day}_csv.tar.xz"
    if path.exists():
        validate_train_archive(path)
        return {"path": str(path), "status": "cached"}
    with session.get(TRAIN_URL.format(day=day), stream=True, timeout=120) as response:
        if response.status_code == 404:
            return {"day": str(day), "status": "train_archive_not_at_source"}
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=path.parent) as tmp:
            staged = Path(tmp) / path.name
            with staged.open("wb") as target:
                shutil.copyfileobj(response.raw, target)
            validate_train_archive(staged)
            staged.replace(path)
    return {"path": str(path), "status": "collected", "bytes": path.stat().st_size}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alert-month", action="append", default=[], metavar="YYYY-MM")
    parser.add_argument("--train-day", action="append", default=[], type=date.fromisoformat)
    parser.add_argument("--refresh-alerts", action="store_true")
    parser.add_argument("--output-root", type=Path,
                        default=Path(__file__).resolve().parents[1] / "data/bronze")
    args = parser.parse_args()
    if not args.alert_month and not args.train_day:
        parser.error("provide at least one alert month or train day")

    with requests.Session() as session:
        retry = Retry(total=2, backoff_factor=1, status_forcelist=(429, 500, 502, 503, 504))
        session.mount("https://", HTTPAdapter(max_retries=retry))
        for month in sorted(set(args.alert_month)):
            print(json.dumps(collect_alerts(session, args.output_root, month, args.refresh_alerts)), flush=True)
        for day in sorted(set(args.train_day)):
            print(json.dumps(collect_train_day(session, args.output_root, day)), flush=True)


if __name__ == "__main__":
    main()
