# Databricks notebook source
"""Score the approved weekly MSTL pickup model for the September replay."""

# COMMAND ----------

# MAGIC %pip install pandas==2.3.3 duckdb xgboost

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import base64
import hashlib
import io
import json
import tempfile
import zlib
from pathlib import Path
from zipfile import ZipFile

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb


dbutils.widgets.text("bundle_dir", "")
directory = Path(dbutils.widgets.get("bundle_dir"))
parts = sorted(directory.glob("september_parity_part_*.txt"))
assert len(parts) == 4
archive_bytes = b"".join(base64.b64decode(part.read_bytes(), validate=True) for part in parts)
with ZipFile(io.BytesIO(archive_bytes)) as archive:
    reference = archive.read("september_reference.parquet")
    manifest = json.loads(archive.read("manifest.json"))
assert hashlib.sha256(reference).hexdigest() == manifest["sha256"]["september_reference.parquet"]

spec = json.loads((directory / "september_pickup_model.json").read_text())
model = base64.b64decode((directory / "september_pickup_model.txt").read_bytes(), validate=True)
mstl = base64.b64decode((directory / "september_pickup_mstl.txt").read_bytes(), validate=True)
assert hashlib.sha256(model).hexdigest() == spec["model_sha256"]
assert hashlib.sha256(mstl).hexdigest() == spec["mstl_sha256"]

with tempfile.TemporaryDirectory() as temporary:
    reference_path = Path(temporary) / "features.parquet"
    mstl_path = Path(temporary) / "mstl.parquet"
    reference_path.write_bytes(reference)
    mstl_path.write_bytes(mstl)
    with duckdb.connect() as con:
        con.execute("SET TimeZone = 'UTC'")
        con.read_parquet(str(reference_path)).create_view("features")
        con.read_parquet(str(mstl_path)).create_view("mstl")
        frame = con.execute("""
            SELECT f.*, m.mstl_trend, m.mstl_daily, m.mstl_weekly
            FROM features f LEFT JOIN mstl m ON m.location_id = f.location_id
                AND m.snapshot_utc = date_trunc('week', f.forecast_origin_utc)
                AND m.mstl_phase = (date_diff('hour', m.snapshot_utc, f.target_hour_utc) + 2) % 168
            WHERE f.location_id BETWEEN 2 AND 263
            ORDER BY f.location_id, f.forecast_origin_utc, f.forecast_horizon
        """).df()

expected_index = pd.MultiIndex.from_product([
    range(2, 264), pd.date_range("2026-09-01T04:00:00Z", periods=714, freq="h"), range(1, 7),
])
keys = ["location_id", "forecast_origin_utc", "forecast_horizon"]
frame["forecast_origin_utc"] = pd.to_datetime(
    frame["forecast_origin_utc"], utc=True,
).astype("datetime64[ns, UTC]")
assert pd.MultiIndex.from_frame(frame[keys]).equals(expected_index)
assert frame[["mstl_trend", "mstl_daily", "mstl_weekly", "total_pickups"]].notna().all().all()

booster = xgb.Booster()
booster.load_model(bytearray(model))
booster.set_param({"device": "cpu", "nthread": 4})
assert booster.feature_names == spec["feature_names"]
features = frame[booster.feature_names].copy()
for name, levels in spec["categorical_levels"].items():
    features[name] = pd.Categorical(features[name], categories=levels)
    assert features[name].notna().all()
matrix = xgb.DMatrix(features, enable_categorical=True, nthread=4)
prediction = np.maximum(booster.predict(matrix), 0)
assert np.isfinite(prediction).all()
errors = prediction.astype("float64") - frame["total_pickups"].to_numpy()
mae, bias = float(np.abs(errors).mean()), float(errors.mean())
assert abs(mae - spec["reference_mae"]) < 1e-4
assert abs(bias - spec["reference_bias"]) < 1e-4

# Transfer compact counts at one decimal of precision for the browser.
encoded_counts = np.rint(prediction * 10)
assert encoded_counts.max() <= np.iinfo("uint16").max
compressed = zlib.compress(encoded_counts.astype("<u2").tobytes())
dbutils.notebook.exit(json.dumps({
    "modelSha256": spec["model_sha256"], "modelVersion": spec["model_version"],
    "firstOriginUtc": "2026-09-01T04:00:00Z", "originCount": 714,
    "zoneCount": 262, "horizons": 6, "cases": len(frame), "mae": mae, "bias": bias,
    "counts": base64.b64encode(compressed).decode("ascii"),
}))
