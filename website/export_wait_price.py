"""Export wait and fare forecasts for a replay, one small file per zone.

Inputs come from notebook 10 and the zone-hour wait and fare table:
  data/gold/wait_price/july_2026_wait_price_forecasts.parquet
  data/gold/wait_price/wait_price_test_metrics.json
  data/gold/zone_hour_wait_price.parquet
The replay timeline is read from dist/replay-data.json so hour indexes match the
pickup replay exactly. No model is loaded here.
"""

import argparse
import json
import math
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DIST = Path(__file__).resolve().parent / "dist"
OUT = DIST / "wait-price"
GOLD = ROOT / "data/gold"
MIN_TRIPS = 5
COLUMNS = {
    "wait": "wait_median_minutes",
    "fareMile": "fare_per_mile",
    "fareMinute": "fare_per_minute",
}


def rounded(values, digits=2):
    return [None if v is None or not math.isfinite(v) else round(float(v), digits) for v in values]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--month", choices=("july", "september"), default="july")
    september = parser.parse_args().month == "september"
    replay = json.loads((DIST / ("september-replay-data.json" if september else "replay-data.json")).read_text(encoding="utf-8"))
    out = DIST / "september-wait-price" if september else OUT
    refresh = GOLD / "model_refresh"
    prediction_path = refresh / "september_wait_fare_forecasts.parquet" if september else GOLD / "wait_price/july_2026_wait_price_forecasts.parquet"
    actual_path = refresh / "zone_hour_wait_price_through_2026-09.parquet" if september else GOLD / "zone_hour_wait_price.parquet"
    first_origin_utc = pd.Timestamp(replay["firstOriginLocal"], tz="America/New_York").tz_convert("UTC")
    start = pd.Timestamp(replay["startLocal"])
    first_hour = int(replay["firstOriginHour"])
    origin_count = int(replay["originCount"])
    hour_count = int(replay["hours"])

    forecasts = pd.read_parquet(prediction_path)
    forecasts["origin_index"] = (
        (forecasts["forecast_origin_utc"] - first_origin_utc) / pd.Timedelta(hours=1)
    ).astype(int)
    assert forecasts["origin_index"].between(0, origin_count - 1).all()
    assert not forecasts.duplicated(["origin_index", "location_id", "forecast_horizon"]).any()

    actual = pd.read_parquet(
        actual_path,
        filters=[("hour", ">=", start), ("hour", "<", start + pd.Timedelta(hours=hour_count))],
    )
    actual["hour_index"] = ((actual["hour"] - start) / pd.Timedelta(hours=1)).astype(int)
    actual["wait_median_minutes"] = (actual["wait_median_seconds"] / 60).where(
        actual["wait_trips"] >= MIN_TRIPS
    )
    enough_price = actual["price_trips"] >= MIN_TRIPS
    actual["fare_per_mile"] = (actual["fare_total"] / actual["miles_total"]).where(enough_price)
    actual["fare_per_minute"] = (actual["fare_total"] / actual["minutes_total"]).where(
        enough_price
    )
    actual_start = first_hour - 6 if september else first_hour
    actual = actual[actual["hour_index"] >= actual_start]
    hours = range(actual_start, hour_count)

    out.mkdir(parents=True, exist_ok=True)
    # The replay map covers zones 2-263; zone 1 (Newark Airport) is outside NYC.
    zone_ids = sorted(int(z) for z in forecasts["location_id"].unique() if 2 <= z <= 263)
    assert zone_ids == list(range(2, 264))
    full_index = pd.MultiIndex.from_product(
        [range(origin_count), range(1, 7)], names=["origin_index", "forecast_horizon"]
    )
    for zone_id in zone_ids:
        zone_forecast = (
            forecasts[forecasts["location_id"] == zone_id]
            .set_index(["origin_index", "forecast_horizon"])
            .reindex(full_index)
        )
        zone_actual = (
            actual[actual["location_id"] == zone_id].set_index("hour_index").reindex(hours)
        )
        payload = {
            "id": zone_id,
            "actualStartHour": actual_start,
            "forecast": {key: rounded(zone_forecast[col].tolist()) for key, col in COLUMNS.items()},
            "actual": {key: rounded(zone_actual[col].tolist()) for key, col in COLUMNS.items()},
        }
        (out / f"zone-{zone_id}.json").write_text(
            json.dumps(payload, separators=(",", ":")), encoding="utf-8"
        )

    if september:
        scored = forecasts.merge(
            actual[["location_id", "hour", "wait_trips", "price_trips", *COLUMNS.values()]],
            left_on=["location_id", "target_hour_local"], right_on=["location_id", "hour"],
            how="left", suffixes=("", "_actual"), validate="many_to_one",
        )
        summary = {"period": "September 2026"}
        for key, col in COLUMNS.items():
            valid = scored.dropna(subset=[col, f"{col}_actual"])
            weight = valid["wait_trips" if key == "wait" else "price_trips"]
            error = (valid[col] - valid[f"{col}_actual"]).abs()
            summary[key] = {"model": float((error * weight).sum() / weight.sum()), "scoredRows": len(valid)}
    else:
        metrics = json.loads((GOLD / "wait_price/wait_price_test_metrics.json").read_text("utf-8"))
        summary = {key: {"model": metrics[col]["xgboost_weighted_mae"],
                         "lastWeek": metrics[col]["last_week_weighted_mae"]} for key, col in COLUMNS.items()}
    summary["zones"] = zone_ids
    summary["originCount"] = origin_count
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(zone_ids)} zone files and summary.json to {out}")


if __name__ == "__main__":
    main()
