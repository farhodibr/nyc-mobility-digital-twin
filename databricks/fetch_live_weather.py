# Databricks notebook source
"""Fetch the ECMWF run eligible for a six-hour NYC demand forecast."""

import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import numpy as np
import pandas as pd

URL = "https://single-runs-api.open-meteo.com/v1/forecast"
VOLUME = Path("/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts")
WEATHER = {
    "temperature_2m": ("forecast_temperature_f", "temperature_forecast_available", {"°F", "° F"}),
    "precipitation": ("forecast_precipitation_in", "precipitation_forecast_available", {"inch"}),
    "rain": ("forecast_rain_in", "rain_forecast_available", {"inch"}),
    "snowfall": ("forecast_snowfall_in", "snowfall_forecast_available", {"inch"}),
    "wind_speed_10m": ("forecast_wind_speed_mph", "wind_forecast_available", {"mp/h", "mph"}),
}


def request_run(run, hours, representatives):
    query = {
        "latitude": ",".join(representatives["request_latitude"].astype(str)),
        "longitude": ",".join(representatives["request_longitude"].astype(str)),
        "run": run.strftime("%Y-%m-%dT%H:%M"), "models": "ecmwf_ifs",
        "hourly": ",".join(WEATHER), "forecast_hours": hours, "timezone": "UTC",
        "temperature_unit": "fahrenheit", "wind_speed_unit": "mph", "precipitation_unit": "inch",
    }
    with urlopen(f"{URL}?{urlencode(query)}", timeout=35) as response:
        return json.load(response)


def build_weather(origin, mapping, fetch=request_run):
    """Use the training policy of a seven-hour delay and six-hour model cycles."""
    origin = pd.Timestamp(origin)
    if origin.tzinfo is None or origin.floor("h") != origin:
        raise ValueError("Forecast origin must be an exact timezone-aware hour")
    origin = origin.tz_convert("UTC")
    expected_run = (origin - pd.Timedelta(hours=7)).floor("6h")
    representatives = mapping.loc[mapping["is_representative"]].sort_values("weather_request_class")
    targets = pd.date_range(origin + pd.Timedelta(hours=1), periods=6, freq="h")
    if len(representatives) != 28 or representatives["weather_request_class"].nunique() != 28:
        raise ValueError("Expected the 28 weather request classes from training")
    run = expected_run
    try:
        responses = fetch(run, 19, representatives)
    except HTTPError as error:
        if error.code not in {400, 404}:
            raise
        detail = error.read().decode("utf-8", errors="replace")
        if error.code == 400 and not any(word in detail.lower() for word in ("not available", "not found", "no data")):
            raise
        run -= pd.Timedelta(hours=6)
        responses = fetch(run, 25, representatives)
    if not isinstance(responses, list) or len(responses) != len(representatives):
        raise ValueError("Open-Meteo did not return one forecast per request class")

    rows = []
    for weather_class, document in zip(representatives["weather_request_class"], responses):
        hourly = document["hourly"]
        timestamps = pd.DatetimeIndex(pd.to_datetime(hourly["time"], utc=True))
        offsets = timestamps.get_indexer(targets)
        if (offsets < 0).any():
            raise ValueError(f"Missing target hours for weather class {weather_class}")
        for name, (_, _, units) in WEATHER.items():
            if document["hourly_units"][name] not in units:
                raise ValueError(f"Unexpected Open-Meteo units for {name}")
        for horizon, (target, offset) in enumerate(zip(targets, offsets), start=1):
            row = {
                "weather_request_class": weather_class, "forecast_origin_utc": origin,
                "forecast_horizon": horizon, "target_hour_utc": target, "selected_model_run_utc": run,
                "selected_run_available_utc": run + pd.Timedelta(hours=7),
                "selected_run_age_hours": int((origin - run) / pd.Timedelta(hours=1)),
                "is_fallback_weather_run": run != expected_run,
            }
            for name, (value, flag, _) in WEATHER.items():
                row[value] = hourly[name][offset]
                row[flag] = row[value] is not None and bool(np.isfinite(row[value]))
                if not row[flag]:
                    row[value] = np.nan
            rows.append(row)

    locations = mapping.loc[mapping["location_id"].between(2, 263),
                            ["weather_request_class", "location_id", "zone_latitude", "zone_longitude"]]
    forecast = pd.DataFrame(rows).merge(locations, on="weather_request_class")
    if len(forecast) != 262 * 6 or forecast.duplicated(["location_id", "forecast_horizon"]).any():
        raise ValueError("Weather coverage does not match the 262-zone forecast grid")
    return forecast.sort_values(["location_id", "forecast_horizon"]), run


def main():
    dbutils.widgets.text("forecast_origin_utc", "")
    requested = dbutils.widgets.get("forecast_origin_utc")
    origin = pd.Timestamp(requested) if requested else pd.Timestamp.now(tz="UTC").floor("h")
    mapping = pd.read_parquet(VOLUME / "deployment_v1" / "weather_request_classes.parquet")
    forecast, run = build_weather(origin, mapping)
    directory = VOLUME / "weather_snapshots" / f"{origin:%Y/%m/%d}"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{origin:%Y%m%dT%H%M%SZ}_{pd.Timestamp.now(tz='UTC'):%H%M%S%f}.parquet"
    forecast.to_parquet(path, index=False)
    summary = {
        "forecast_origin_utc": origin.isoformat(), "weather_run_utc": run.isoformat(),
        "rows": len(forecast), "zones": forecast["location_id"].nunique(),
        "rows_with_all_weather": int(forecast[[flag for _, flag, _ in WEATHER.values()]].all(axis=1).sum()),
        "fallback": bool(forecast["is_fallback_weather_run"].iloc[0]), "path": str(path),
    }
    dbutils.notebook.exit(json.dumps(summary))


if "dbutils" in globals():
    main()
