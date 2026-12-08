# Databricks notebook source
"""Score a complete forecast feature batch against a saved Ticketmaster snapshot."""

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import shapely
import xgboost as xgb
from shapely.strtree import STRtree

if "dbutils" in globals():
    sys.path.insert(0, "/Workspace/Users/farhodibr@gmail.com/NYC Mobility Digital Twin")

from concerts import add_concert_windows

BUNDLE = Path("/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts/deployment_v1")
KEYS = ["location_id", "forecast_origin_utc", "forecast_horizon"]


def map_venues(snapshot, zones):
    events = pd.DataFrame(snapshot["events"])
    if events.empty:
        return events.reindex(columns=["location_id", "start_at_utc"])
    polygons = [shapely.geometry.shape(row["geometry"]) for row in zones["features"]]
    zone_ids = np.array([int(row["properties"]["LocationID"]) for row in zones["features"]])
    venues = events.drop_duplicates("venue_id").copy()
    for coordinate in ("longitude", "latitude"):
        venues[coordinate] = pd.to_numeric(venues[coordinate], errors="coerce")
    venues = venues[venues["longitude"].between(-180, 180) & venues["latitude"].between(-90, 90)]
    points = shapely.points(venues["longitude"], venues["latitude"])
    point_index, polygon_index = STRtree(polygons).query(points, predicate="within")
    matches = pd.DataFrame({
        "venue_id": venues.iloc[point_index]["venue_id"].to_numpy(),
        "location_id": zone_ids[polygon_index],
    }).drop_duplicates()
    matches = matches[~matches["venue_id"].duplicated(keep=False)]
    return events.merge(matches, on="venue_id", how="inner", validate="many_to_one")


def score(batch, snapshot, zones, bundle=BUNDLE, *, issued_at=None):
    batch = batch.copy()
    for name in ("forecast_origin_utc", "target_hour_utc"):
        batch[name] = pd.to_datetime(batch[name], utc=True)
    grid = pd.MultiIndex.from_product([range(2, 264), range(1, 7)])
    pairs = pd.MultiIndex.from_frame(batch[["location_id", "forecast_horizon"]])
    if batch["forecast_origin_utc"].nunique() != 1 or not pairs.is_unique or not pairs.sort_values().equals(grid):
        raise ValueError("Expected a single forecast origin with all 262 zones and horizons 1–6")
    origin = batch["forecast_origin_utc"].iloc[0]
    if not batch["target_hour_utc"].eq(origin + pd.to_timedelta(batch["forecast_horizon"], unit="h")).all():
        raise ValueError("Target hours disagree with the forecast origin and horizon")
    issued_at = origin if issued_at is None else pd.to_datetime(issued_at, utc=True)
    fetched = pd.to_datetime(snapshot["fetched_at_utc"], utc=True)
    if not origin <= issued_at < origin + pd.Timedelta(hours=1):
        raise ValueError("Issue the forecast before the first target hour")
    if pd.isna(fetched) or not issued_at - pd.Timedelta(hours=1) <= fetched <= issued_at:
        raise ValueError("Use a concert snapshot saved within the hour before issuance")

    mapped = map_venues(snapshot, zones)
    batch = add_concert_windows(batch, mapped)
    manifest = json.loads((bundle / "manifest.json").read_text())
    predictions = batch[[*KEYS, "target_hour_utc"]].copy()
    for name, spec in manifest["models"].items():
        model_path = bundle / spec["file"]
        if hashlib.sha256(model_path.read_bytes()).hexdigest() != spec["sha256"]:
            raise ValueError(f"Model hash mismatch: {name}")
        frame = batch[spec["feature_names"]].copy()
        for column, levels in spec["categories"].items():
            frame[column] = pd.Categorical(frame[column], categories=levels)
            if frame[column].isna().any():
                raise ValueError(f"Unknown or missing category: {column}")
        model = xgb.Booster(params={"device": "cpu", "nthread": 4}, model_file=model_path)
        values = model.predict(xgb.DMatrix(frame, enable_categorical=True))
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite predictions: {name}")
        predictions[name] = np.maximum(values, 0)
    return batch, predictions, mapped


def main():
    dbutils.widgets.text("feature_path", "")
    dbutils.widgets.text("concert_snapshot_path", "")
    dbutils.widgets.text("verify_only", "false")
    zones = json.loads((BUNDLE / "taxi_zones.geojson").read_text())
    if dbutils.widgets.get("verify_only") == "true":
        inputs = pd.read_parquet(BUNDLE / "parity_features.parquet")
        origin = pd.Timestamp(inputs["forecast_origin_utc"].iloc[0])
        snapshot = {"fetched_at_utc": origin.isoformat(), "events": []}
        batch, predictions, _ = score(inputs, snapshot, zones)
        reference = pd.read_parquet(BUNDLE / "parity_predictions.parquet")
        pd.testing.assert_frame_equal(predictions[KEYS], reference[KEYS])
        columns = reference.columns.difference(KEYS)
        np.testing.assert_allclose(predictions[columns], reference[columns], rtol=2e-5, atol=1e-5)
        dbutils.notebook.exit(json.dumps({"verification": "passed", "rows": len(batch), "models": len(columns)}))
        return
    feature_path = dbutils.widgets.get("feature_path")
    concert_path = dbutils.widgets.get("concert_snapshot_path")
    if not feature_path or not concert_path:
        raise ValueError("Supply a complete feature batch and its saved Ticketmaster snapshot")
    snapshot = json.loads(Path(concert_path.removeprefix("dbfs:")).read_text())
    batch, predictions, mapped = score(pd.read_parquet(feature_path.removeprefix("dbfs:")), snapshot, zones)
    root = BUNDLE.parent / "forecast_runs"
    root.mkdir(exist_ok=True)
    origin = batch["forecast_origin_utc"].iloc[0]
    run = root / f"{origin:%Y%m%dT%H%M%SZ}_{pd.Timestamp.now(tz='UTC'):%H%M%S%f}"
    run.mkdir()
    batch.to_parquet(run / "features.parquet", index=False)
    predictions.to_parquet(run / "forecasts.parquet", index=False)
    result = {
        "origin_utc": origin.isoformat(), "concert_snapshot": concert_path,
        "mapped_concerts": len(mapped), "core_concert_rows": int(batch["is_concert_window"].sum()),
        "wide_concert_rows": int(batch["is_wide_concert_window"].sum()),
        "forecast_rows": len(predictions), "output": str(run),
    }
    (run / "manifest.json").write_text(json.dumps(result), encoding="utf-8")
    dbutils.notebook.exit(json.dumps(result))


if "dbutils" in globals():
    main()
