"""Package verified September pickup forecasts and replay context for the site."""

import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd


WEBSITE = Path(__file__).resolve().parent
DIST = WEBSITE / "dist"
REFRESH = WEBSITE.parent / "data/gold/model_refresh"
FIRST = pd.Timestamp("2026-09-01")
START = FIRST - pd.Timedelta(days=14)
END = pd.Timestamp("2026-10-01")
ORIGINS = 714
HOURS = (END - START) // pd.Timedelta(hours=1)
HOUR = pd.Timedelta(hours=1)


def main():
    forecasts_path = REFRESH / "tweedie_12_website_staging/september-forecasts-tweedie.json"
    forecasts = json.loads(forecasts_path.read_text(encoding="utf-8"))
    assert forecasts["originCount"] == ORIGINS and forecasts["cases"] == ORIGINS * 262 * 6
    july = json.loads((DIST / "replay-data.json").read_text(encoding="utf-8"))
    counts = pd.read_parquet(
        REFRESH / "zone_hour_wait_price_through_2026-09.parquet",
        columns=["hour", "location_id", "trips"],
        filters=[("hour", ">=", START), ("hour", "<", END)],
    )
    assert counts["hour"].nunique() == HOURS
    matrix = counts.pivot(index="location_id", columns="hour", values="trips").reindex(
        index=range(1, 264), columns=pd.date_range(START, periods=HOURS, freq="h"),
    ).fillna(0).astype(int)

    flags = ["is_post_game_demand", "is_concert_window", "is_wide_concert_window"]
    weather_fields = {"t": "forecast_temperature_f", "p": "forecast_precipitation_in",
                      "w": "forecast_wind_speed_mph"}
    keys = ["forecast_origin_utc", "forecast_horizon", "location_id"]
    features = pd.read_parquet(REFRESH / "production_features_202609.parquet", columns=[
        *keys, "target_hour_local", "weather_request_class", "selected_run_age_hours",
        *weather_fields.values(), *flags,
    ])
    first_utc = FIRST.tz_localize("America/New_York").tz_convert("UTC")
    origins = pd.to_datetime(features["forecast_origin_utc"], utc=True)
    features["origin"] = (origins - first_utc) // HOUR
    assert len(features) == ORIGINS * 263 * 6 and not features.duplicated(keys).any()
    assert (features["origin"].min(), features["origin"].max()) == (0, ORIGINS - 1)
    mapping = features[["location_id", "weather_request_class"]].drop_duplicates()
    assert len(mapping) == 263
    request_class = mapping.set_index("location_id")["weather_request_class"]
    weather = []
    weather_rows = features.drop_duplicates(
        ["weather_request_class", "origin", "forecast_horizon"],
    ).sort_values(["origin", "forecast_horizon"])
    for cls, values in weather_rows.groupby("weather_request_class"):
        assert len(values) == ORIGINS * 6 and np.isfinite(values[list(weather_fields.values())]).all().all()
        weather.append({"class": int(cls), **{
            key: values[field].round(3 if key == "p" else 1).tolist()
            for key, field in weather_fields.items()
        }})
    events = features.loc[features[flags].any(axis=1)].drop_duplicates(["target_hour_local", "location_id"])
    mask = events[flags].astype(int).to_numpy() @ np.array([1, 2, 4])
    run_ages = features[["origin", "selected_run_age_hours"]].drop_duplicates().sort_values("origin")
    assert len(run_ages) == ORIGINS
    document = {
        "startLocal": START.isoformat(), "firstOriginLocal": FIRST.isoformat(),
        "originCount": ORIGINS, "firstOriginHour": (FIRST - START) // HOUR, "hours": HOURS,
        "zones": [{**zone, "weatherClass": int(request_class[zone["id"]])} for zone in july["zones"]],
        "mapPaths": july["mapPaths"], "counts": matrix.to_numpy().tolist(), "weather": weather,
        "events": list(zip(((events["target_hour_local"] - START) // HOUR).tolist(),
                           events["location_id"].astype(int).tolist(), mask.tolist())),
        "runAges": run_ages["selected_run_age_hours"].astype(int).tolist(),
    }
    (DIST / "september-replay-data.json").write_text(
        json.dumps(document, separators=(",", ":"), allow_nan=False), encoding="utf-8",
    )
    shutil.copyfile(forecasts_path, DIST / "september-forecasts.json")


if __name__ == "__main__":
    main()
