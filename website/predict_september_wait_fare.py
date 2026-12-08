"""Refit Notebook 10's selected models and prepare September replay forecasts."""

import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ride_demand.modeling import wait_price as wp
from ride_demand.modeling.contract import CATEGORICAL_LEVELS

GOLD = ROOT / "data/gold"
REFRESH = GOLD / "model_refresh"
SNAPSHOT = ROOT.parent / "huggingface_upload/data/gold/production_model/hourly_zone_horizon_features/availability_delay=7h"
FEATURES = list(wp.feature_names())


def design(frame):
    result = frame[FEATURES].copy()
    for column in wp.CATEGORICAL_FEATURES:
        result[column] = pd.Categorical(result[column], categories=CATEGORICAL_LEVELS[column])
        assert result[column].notna().all()
    return result


class MonthlyRows(xgb.DataIter):
    def __init__(self, con, files, target, ratio):
        self.con, self.files, self.target, self.ratio = con, files, target, ratio
        self.reset()
        super().__init__()

    def reset(self):
        self.index = 0

    def next(self, input_data):
        while self.index < len(self.files):
            path = self.files[self.index]
            self.index += 1
            self.con.read_parquet(str(path), hive_partitioning=False).create_view("monthly", replace=True)
            source = """SELECT f.* FROM monthly f JOIN splits s USING (forecast_origin_utc)
                        WHERE s.split IN ('training','validation','test')"""
            frame = self.con.sql(wp.model_rows_query(source)).df()
            label = frame[self.target.name]
            if self.ratio:
                label = label / frame[f"{self.target.name}_level_7d"]
            usable = np.isfinite(label)
            if usable.any():
                input_data(data=design(frame.loc[usable]), label=label.loc[usable],
                           weight=frame.loc[usable, self.target.weight_column])
                return True
        return False


def main():
    source = SNAPSHOT if SNAPSHOT.is_dir() else GOLD / "production_model/hourly_zone_horizon_features/availability_delay=7h"
    files = sorted(source.glob("year=*/month=*/*.parquet"))
    assert files
    spec = json.loads((GOLD / "wait_price/wait_price_test_metrics.json").read_text(encoding="utf-8"))
    output = REFRESH / "september_wait_fare_models"
    output.mkdir(exist_ok=True)
    params = dict(objective="reg:squarederror", eta=0.05, max_depth=8, min_child_weight=50,
                  subsample=0.8, colsample_bytree=0.8, tree_method="hist", device="cuda",
                  max_cat_to_onehot=1, eval_metric="mae", seed=42, nthread=8)
    with duckdb.connect() as con:
        con.execute("SET TimeZone='UTC'; SET threads=6")
        con.read_parquet(str(source / "manifests/production_forecast_origin_split_manifest.parquet")).create_view("splits")
        wp.create_zone_hour_targets(con, (GOLD / "zone_hour_wait_price.parquet").as_posix())
        wp.create_lagged_features(con)
        for target in wp.TARGETS:
            path = output / f"{target.name}.ubj"
            if path.exists():
                continue
            choice = spec[target.name]
            print(f"Building the training matrix for {target.name}", flush=True)
            matrix = xgb.QuantileDMatrix(
                MonthlyRows(con, files, target, choice["model_version"] == "ratio"),
                enable_categorical=True, nthread=8,
            )
            assert matrix.num_row() > 0
            print(f"Training {target.name} on {matrix.num_row():,} weighted rows", flush=True)
            model = xgb.train(params, matrix, num_boost_round=choice["trees"])
            temporary = path.with_suffix(".partial.ubj")
            model.save_model(temporary)
            temporary.replace(path)
            del model, matrix

        wp.create_zone_hour_targets(con, (REFRESH / "zone_hour_wait_price_through_2026-09.parquet").as_posix())
        wp.create_lagged_features(con)
        con.read_parquet(str(REFRESH / "production_features_202609.parquet")).create_view("september")
        frame = con.sql(wp.model_rows_query("SELECT * FROM september WHERE location_id BETWEEN 2 AND 263")).df()

    keys = ["forecast_origin_utc", "location_id", "forecast_horizon"]
    assert len(frame) == 1_122_408 and not frame.duplicated(keys).any()
    forecasts = frame[[*keys, "target_hour_local"]].copy()
    matrix = xgb.DMatrix(design(frame), enable_categorical=True, nthread=8)
    for target in wp.TARGETS:
        model = xgb.Booster()
        model.load_model(output / f"{target.name}.ubj")
        model.set_param({"device": "cpu", "nthread": 8})
        prediction = model.predict(matrix)
        level = frame[f"{target.name}_level_7d"]
        if spec[target.name]["model_version"] == "ratio":
            prediction = prediction * level.to_numpy()
        forecasts[target.name] = np.where(level.notna(), np.maximum(prediction, 0), np.nan)
    forecasts["forecast_origin_utc"] = pd.to_datetime(forecasts["forecast_origin_utc"], utc=True)
    forecasts.to_parquet(REFRESH / "september_wait_fare_forecasts.parquet", index=False)
    print(f"Saved {len(forecasts):,} forecast rows.", flush=True)


if __name__ == "__main__":
    main()
