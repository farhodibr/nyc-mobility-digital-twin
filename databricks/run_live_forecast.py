# Databricks notebook source
"""Build, score and save one current NYC mobility forecast batch."""

import json
import sys
from datetime import timedelta
from pathlib import Path

import holidays
import numpy as np
import pandas as pd
import xgboost as xgb

WORKSPACE = "/Workspace/Users/farhodibr@gmail.com/NYC Mobility Digital Twin"
sys.path.insert(0, WORKSPACE)

from fetch_live_concerts import fetch_concerts
from fetch_live_sports import add_sports_window, fetch_sports
from fetch_live_weather import build_weather
from score_live_forecast import BUNDLE, score

NY = "America/New_York"
UNOFFICIAL_HOLIDAYS = {(1, 1), (3, 17), (10, 31), (12, 31)}
SEASONAL = ["mstl_daily", "mstl_weekly"]
WEBSITE_WEATHER = ["forecast_temperature_f", "forecast_rain_in", "forecast_snowfall_in",
                   "forecast_wind_speed_mph"]

WEATHER_PRESETS = {
    "dry": "Dry · no rain or snow",
    "rain": "Rain · 0.25 in per hour",
    "warmer": "Warmer · +10°F",
    "cooler": "Cooler · −10°F",
    "windy": "Windy · 25 mph",
}


def pickup_scenario_scorer(rows, bundle=BUNDLE):
    spec = json.loads((bundle / "manifest.json").read_text())["models"]["pickup_count"]
    model = xgb.Booster(params={"device": "cpu", "nthread": 4}, model_file=bundle / spec["file"])
    frame = rows[spec["feature_names"]].copy()
    for column, levels in spec["categories"].items():
        frame[column] = pd.Categorical(frame[column], categories=levels)
    def predict(**overrides):
        inputs = frame.assign(**overrides)
        values = model.predict(xgb.DMatrix(inputs, enable_categorical=True))
        if not np.isfinite(values).all():
            raise ValueError("Non-finite pickup scenario prediction")
        return np.maximum(values, 0)
    return predict


def weather_scenario_scores(features):
    predict = pickup_scenario_scorer(features)
    def precipitation(amount):
        return predict(forecast_precipitation_in=amount, forecast_rain_in=amount,
                       forecast_snowfall_in=0.0, precipitation_forecast_available=True,
                       rain_forecast_available=True, snowfall_forecast_available=True)
    temperature = features["forecast_temperature_f"]
    keys = ["location_id", "target_hour_utc"]
    return features[keys].assign(
        weather_pickups_dry=precipitation(0.0),
        weather_pickups_rain=precipitation(0.25),
        weather_pickups_warmer=predict(forecast_temperature_f=temperature + 10),
        weather_pickups_cooler=predict(forecast_temperature_f=temperature - 10),
        weather_pickups_windy=predict(forecast_wind_speed_mph=25.0, wind_forecast_available=True),
    )


def baseball_scenario(features, forecasts, stadium, bundle=BUNDLE):
    """Score both states of the venue-zone post-game flag for each target hour."""
    rows = features.loc[features["location_id"].eq(stadium)].sort_values("target_hour_utc")
    predict = pickup_scenario_scorer(rows, bundle)
    off = predict(is_post_game_demand=False)
    on = predict(is_post_game_demand=True)
    live = forecasts.loc[forecasts["location_id"].eq(stadium)].sort_values("target_hour_utc")["pickup_count"]
    np.testing.assert_allclose(np.where(rows["is_post_game_demand"], on, off), live, rtol=1e-6)
    return {"location_id": stadium, "runtime_minutes": 160, "hours": [
        {"target_hour_utc": target.isoformat(), "without_game": float(a), "post_game": float(b)}
        for target, a, b in zip(rows["target_hour_utc"], off, on)
    ]}


def website_events(mapped, games, first_hour, last_hour):
    events = []
    for kind, source, records in (("Concert", "Ticketmaster", mapped.to_dict("records")),
                                  ("Sports", "ESPN", games)):
        for record in records:
            start = pd.to_datetime(record["start_at_utc"], utc=True)
            if kind == "Sports":
                end = pd.to_datetime(record["estimated_end_at_utc"], utc=True)
                end_label = "Estimated end"
            else:
                no_specific_end = record.get("end_no_specific_time") == True
                end = pd.to_datetime(record.get("end_at_utc"), utc=True, errors="coerce")
                if not no_specific_end and pd.isna(end):
                    date, clock = record.get("end_local_date"), record.get("end_local_time")
                    if isinstance(date, str) and isinstance(clock, str):
                        end = pd.to_datetime(f"{date}T{clock}", errors="coerce")
                        end = end.tz_localize(NY, ambiguous="NaT", nonexistent="NaT")
                end_label = "Approximate published end" if record.get("end_approximate") == True else "Published end"
                if no_specific_end or pd.isna(end) or end <= start:
                    end = start + pd.Timedelta(hours=3)
                    end_label = "Estimated end · 3 hours after start"
            if start >= last_hour + pd.Timedelta(hours=1) or end + pd.Timedelta(hours=1) <= first_hour:
                continue
            events.append({
                "location_id": int(record["location_id"]), "name": record["name"],
                "venue": record.get("venue"), "kind": kind, "source": source,
                "start_at_utc": start.isoformat(), "end_at_utc": end.tz_convert("UTC").isoformat(),
                "end_label": end_label,
            })
    return sorted(events, key=lambda event: event["start_at_utc"])


def add_calendar(batch):
    target = batch["target_hour_utc"].dt.tz_convert(NY)
    weekday = target.dt.dayofweek
    hour = target.dt.hour
    weekend = weekday.ge(5)
    holiday_dates = holidays.US(state="NY", years=sorted(target.dt.year.unique()))
    return batch.assign(
        target_hour_local=target.dt.tz_localize(None),
        day_of_week=weekday, hour_of_day=hour, month=target.dt.month, is_weekend=weekend,
        is_weekday_rush_hour=~weekend & (hour.between(7, 9) | hour.between(16, 18)),
        is_weekend_night=weekend & (hour.ge(22) | hour.le(2)),
        is_holiday=target.dt.date.map(lambda day: day in holiday_dates),
        is_unofficial_holiday=target.dt.date.map(lambda day: (day.month, day.day) in UNOFFICIAL_HOLIDAYS),
    )


def add_prior_year_mstl(batch, cache):
    origin = batch["forecast_origin_utc"].iloc[0]
    source = origin.floor("D") - pd.Timedelta(days=origin.dayofweek + 364)
    profile = pd.read_parquet(cache, filters=[("snapshot_utc", "==", source)],
                              columns=["location_id", "mstl_phase", *SEASONAL])
    phase_zero = (source - pd.Timedelta(hours=2)).tz_convert(NY)
    target = batch["target_hour_utc"].dt.tz_convert(NY)
    phase = (24 * (target.dt.dayofweek - phase_zero.dayofweek) + target.dt.hour - phase_zero.hour) % 168
    features = batch.assign(mstl_phase=phase).merge(
        profile, on=["location_id", "mstl_phase"], how="left", validate="many_to_one",
    )
    if not np.isfinite(features[SEASONAL].to_numpy()).all():
        raise ValueError(f"Incomplete prior-year MSTL snapshot for {source.isoformat()}")
    return features, source


def archive_snapshot(name, snapshot, stamp):
    root = f"dbfs:{BUNDLE.parent}"
    path = f"{root}/{name}/{stamp:%Y/%m/%d}/{stamp:%H%M%S_%f}.json"
    dbutils.fs.mkdirs(path.rsplit("/", 1)[0])
    if not dbutils.fs.put(path, json.dumps(snapshot), overwrite=False):
        raise RuntimeError(f"Could not save snapshot: {name}")
    return path


def main():
    mapping = pd.read_parquet(BUNDLE / "weather_request_classes.parquet")
    zones = json.loads((BUNDLE / "taxi_zones.geojson").read_text())
    api_key = dbutils.secrets.get(scope="nyc-mobility-forecast", key="ticketmaster-api-key").strip()
    if not api_key:
        raise ValueError("The Ticketmaster API key is empty")

    for _ in range(2):
        origin = pd.Timestamp.now(tz="UTC").floor("h")
        weather, weather_run = build_weather(origin, mapping)
        sports_at = pd.Timestamp.now(tz="UTC")
        games = fetch_sports(origin, origin + pd.Timedelta(hours=6))
        concerts_at = pd.Timestamp.now(tz="UTC")
        concerts = fetch_concerts(api_key, origin - timedelta(days=1), origin + timedelta(days=1))
        if pd.Timestamp.now(tz="UTC").floor("h") == origin:
            break
    else:
        raise RuntimeError("The forecast hour changed while collecting live inputs")

    sports_snapshot = {"fetched_at_utc": sports_at.isoformat(), "source": "ESPN", "games": games}
    concert_snapshot = {"fetched_at_utc": concerts_at.isoformat(), "event_count": len(concerts), "events": concerts}
    sports_path = archive_snapshot("sports_snapshots", sports_snapshot, sports_at)
    concerts_path = archive_snapshot("concert_snapshots", concert_snapshot, concerts_at)

    features = add_sports_window(add_calendar(weather), games)
    features, seasonality_source = add_prior_year_mstl(features, BUNDLE / "mstl_weekly_profiles.parquet")
    issued_at = pd.Timestamp.now(tz="UTC")
    features, forecasts, mapped = score(features, concert_snapshot, zones, issued_at=issued_at)
    forecasts["issued_at_utc"] = issued_at
    root = BUNDLE.parent / "forecast_runs"
    root.mkdir(exist_ok=True)
    output = root / f"{origin:%Y%m%dT%H%M%SZ}_{issued_at:%H%M%S%f}"
    output.mkdir()
    features.to_parquet(output / "features.parquet", index=False)
    forecasts.to_parquet(output / "forecasts.parquet", index=False)
    website_fields = ["location_id", "forecast_horizon", "target_hour_utc", "pickup_count",
                      "wait_median_minutes", "fare_per_mile", "fare_per_minute"]
    keys = ["location_id", "target_hour_utc"]
    website_rows = forecasts[website_fields].merge(features[keys + WEBSITE_WEATHER], on=keys,
                                                   how="left", validate="one_to_one")
    weather_scores = weather_scenario_scores(features)
    website_rows = website_rows.merge(weather_scores, on=keys, how="left", validate="one_to_one")
    website_feed = {
        "forecast_origin_utc": origin.isoformat(), "issued_at_utc": issued_at.isoformat(),
        "zones": 262, "horizons": 6,
        "forecasts": json.loads(website_rows.to_json(orient="records", date_format="iso")),
        "weather_presets": WEATHER_PRESETS,
        "baseball_scenarios": {
            "yankees": baseball_scenario(features, forecasts, 247),
            "mets": baseball_scenario(features, forecasts, 93),
        },
        "events": website_events(mapped, games, forecasts["target_hour_utc"].min(),
                                 forecasts["target_hour_utc"].max()),
    }
    (output / "website_forecast.json").write_text(json.dumps(website_feed, separators=(",", ":")), encoding="utf-8")
    summary = {
        "origin_utc": origin.isoformat(), "issued_at_utc": issued_at.isoformat(),
        "weather_run_utc": weather_run.isoformat(), "mstl_source_week_utc": seasonality_source.isoformat(),
        "sports_snapshot": sports_path, "concert_snapshot": concerts_path,
        "zones": int(forecasts["location_id"].nunique()), "rows": len(forecasts),
        "predictions": len(forecasts) * 4, "mapped_concert_events": len(mapped),
        "sport_window_rows": int(features["is_post_game_demand"].sum()),
        "concert_window_rows": int(features["is_wide_concert_window"].sum()),
        "output": str(output), "website_feed": str(output / "website_forecast.json"),
    }
    (output / "manifest.json").write_text(json.dumps(summary), encoding="utf-8")
    dbutils.jobs.taskValues.set(key="website_feed", value=summary["website_feed"])
    dbutils.notebook.exit(json.dumps(summary))


if "dbutils" in globals():
    main()
