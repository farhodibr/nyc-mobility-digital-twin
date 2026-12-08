"""Verify Tweedie forecasts and package them for the September replay preview."""

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

WEBSITE = Path(__file__).resolve().parent
REFRESH = WEBSITE.parent / "data/gold/model_refresh"
STAGING = REFRESH / "tweedie_12_website_staging"
KEYS = ["location_id", "forecast_origin_utc", "forecast_horizon"]


def main():
    original = json.loads((WEBSITE / "dist/september-forecasts.json").read_text(encoding="utf-8"))
    metrics = json.loads((STAGING / "metrics.json").read_text(encoding="utf-8"))
    predictions = pd.read_parquet(STAGING / "september_pickups.parquet")
    actual = pd.read_parquet(REFRESH / "production_features_202609.parquet", columns=[*KEYS, "total_pickups"])
    expected = pd.MultiIndex.from_product(
        [[zone["id"] for zone in original["zones"]],
         pd.date_range(original["firstOriginUtc"], periods=original["originCount"], freq="h"),
         range(1, original["horizons"] + 1)],
        names=KEYS,
    )
    for frame in (predictions, actual):
        frame["forecast_origin_utc"] = pd.to_datetime(frame["forecast_origin_utc"], utc=True).astype("datetime64[ns, UTC]")
    predictions = predictions.set_index(KEYS, verify_integrity=True)
    if len(predictions) != original["cases"] or not expected.difference(predictions.index).empty:
        raise ValueError("Tweedie forecast keys differ from the current September replay")
    values = predictions.reindex(expected)["predicted_pickups"].to_numpy(dtype="float64")
    observed = actual.set_index(KEYS, verify_integrity=True).reindex(expected)["total_pickups"].to_numpy(dtype="float64")
    error = values - observed
    mae, bias = float(np.abs(error).mean()), float(error.mean())
    if not np.allclose([mae, bias], [metrics["september"][key] for key in ("mae", "bias")], atol=1e-6, rtol=0):
        raise ValueError("Forecast metrics differ from the training run")
    if not np.isclose(mae, 14.113619976095599, atol=1e-5, rtol=0):
        raise ValueError("The export did not reproduce the evaluated Tweedie model")
    rounded = np.round(values, 1)
    zones = [{"id": zone["id"], "original": row.tolist()}
             for zone, row in zip(original["zones"], rounded.reshape(len(original["zones"]), -1))]
    payload = {key: original[key] for key in ("firstOriginUtc", "originCount", "zoneCount", "horizons", "cases")}
    payload.update(modelVersion="citywide_pickup_weekly_mstl_tweedie_12",
                   modelSha256=hashlib.sha256((STAGING / "model.ubj").read_bytes()).hexdigest(),
                   mode="retrospective replay; weekly MSTL; Tweedie power 1.2",
                   mae=mae, bias=bias, zones=zones)
    (STAGING / "september-forecasts-tweedie.json").write_text(
        json.dumps(payload, separators=(",", ":"), allow_nan=False), encoding="utf-8",
    )
    print(f"Verified {len(values):,} forecasts | MAE {mae:.6f} | bias {bias:.6f}")


if __name__ == "__main__":
    main()
