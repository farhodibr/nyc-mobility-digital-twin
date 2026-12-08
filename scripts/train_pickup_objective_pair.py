"""Compare squared error and Tweedie with and without weekly MSTL features."""

import argparse
import json
import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
import xgboost as xgb

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ride_demand.modeling.contract import CATEGORICAL_LEVELS

REFRESH = ROOT / "data/gold/model_refresh"
UPLOAD = ROOT.parent / "huggingface_upload"
SAVED_RUN = REFRESH / "citywide_pickup_mstl_oct2024_jul2026_v1"
COUNTS = (24_208_800, 1_160_136, 1_122_408)
MSTL = {"mstl_trend", "mstl_daily", "mstl_weekly"}


def read_month(con, path, features, smoke):
    columns = ", ".join(
        f'{"m" if name in MSTL else "f"}."{name}"' for name in features
    )
    source = "read_parquet(?, hive_partitioning=false)"
    parameters = [path.as_posix()]
    join = ""
    if MSTL.issubset(features):
        cache = ("mstl_citywide_sep2026.parquet" if path.stem.endswith("202609")
                 else "mstl_citywide_oct2024_aug2026.parquet")
        source = f"""(SELECT *, date_trunc('week', forecast_origin_utc) AS snapshot,
            (date_diff('hour', date_trunc('week', forecast_origin_utc), target_hour_utc)+2)%168 AS phase
            FROM {source})"""
        join = """LEFT JOIN read_parquet(?) m ON m.location_id = f.location_id
            AND m.snapshot_utc = f.snapshot AND m.mstl_phase = f.phase"""
        parameters.append((REFRESH / cache).as_posix())
    limit = "LIMIT 4096" if smoke else ""
    frame = con.execute(f"""
        SELECT {columns}, total_pickups, f.forecast_origin_utc, target_hour_utc
        FROM {source} f {join}
        WHERE f.location_id BETWEEN 2 AND 263 AND forecast_horizon BETWEEN 1 AND 6
          AND forecast_origin_utc >= TIMESTAMPTZ '2024-10-28 00:00:00+00'
        ORDER BY f.location_id, forecast_origin_utc, forecast_horizon
        {limit}
    """, parameters).df()
    if MSTL.issubset(features) and not np.isfinite(frame[sorted(MSTL)].to_numpy()).all():
        raise ValueError(f"Incomplete MSTL features: {path}")
    for name in features:
        if name in CATEGORICAL_LEVELS:
            frame[name] = pd.Categorical(frame[name], categories=CATEGORICAL_LEVELS[name])
            if frame[name].isna().any():
                raise ValueError(f"Unknown category in {name}: {path}")
    labels = frame["total_pickups"]
    if not np.isfinite(labels).all() or (labels < 0).any():
        raise ValueError(f"Invalid pickup labels: {path}")
    return frame


class TrainingMonths(xgb.DataIter):
    def __init__(self, con, files, features, smoke):
        super().__init__()
        self.con = con
        self.files = files
        self.features = features
        self.smoke = smoke
        self.reset()

    def reset(self):
        self.remaining = iter(self.files)

    def next(self, input_data):
        path = next(self.remaining, None)
        if path is None:
            return False
        frame = read_month(self.con, path, self.features, self.smoke)
        input_data(data=frame[self.features], label=frame["total_pickups"])
        return True


def predict(model, matrix):
    return np.maximum(model.predict(matrix, iteration_range=(0, model.best_iteration + 1)), 0)


def score(predicted, frame):
    if not np.isfinite(predicted).all():
        raise ValueError("Nonfinite predictions")
    error = predicted.astype("float64") - frame["total_pickups"].to_numpy()
    local = frame["target_hour_utc"].dt.tz_convert("America/New_York")
    weekday = local.dt.dayofweek < 5
    return {
        "mae": float(np.abs(error).mean()),
        "bias": float(error.mean()),
        "weekday_8am_bias": float(error[weekday & (local.dt.hour == 8)].mean()),
        "weekend_4pm_bias": float(error[~weekday & (local.dt.hour == 16)].mean()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--smoke", action="store_true", help="Fit both objectives on a small sample")
    parser.add_argument("--mstl", action="store_true", help="Use Notebook 11's weekly MSTL configuration")
    parser.add_argument("--sweep", action="store_true", help="Compare Tweedie powers on August only")
    parser.add_argument("--power", type=float, help="Score a single Tweedie power on September")
    parser.add_argument("--export-dir", type=Path, help="Save a fitted model and keyed September predictions")
    args = parser.parse_args()
    if args.power is not None and (args.sweep or not 1 <= args.power < 2):
        parser.error("--power requires a value in [1, 2) and cannot be used with --sweep")
    if args.export_dir is not None and (args.power is None or args.smoke):
        parser.error("--export-dir requires a full run with --power")
    models = json.loads((SAVED_RUN / "metadata.json").read_text())["models"]
    params = models["XGBoost + MSTL" if args.mstl else "XGBoost"]
    features = params["feature_names"]
    settings = params["parameters"]
    files = sorted(
        path for path in (UPLOAD / "data/gold/production_model").rglob("production_features_*.parquet")
        if "202410" <= path.stem[-6:] <= "202606"
    )
    files.append(ROOT.parent / "july_simulation/month_dataset/production_features_202607_simulation.parquet")
    if len(files) != 22:
        raise ValueError(f"Expected 22 training months, found {len(files)}")
    if args.smoke:
        files = files[-1:]
        settings = {**settings, "device": "cpu", "nthread": 4}

    with duckdb.connect() as con:
        con.execute("SET TimeZone='UTC'; SET threads=4")
        training = xgb.QuantileDMatrix(
            TrainingMonths(con, files, features, args.smoke),
            enable_categorical=True, nthread=settings["nthread"],
        )
        august = read_month(con, REFRESH / "production_features_202608.parquet", features, args.smoke)
        if not args.sweep:
            september = read_month(con, REFRESH / "production_features_202609.parquet", features, args.smoke)
    if not args.smoke and (training.num_row(), len(august)) != COUNTS[:2]:
        raise ValueError("The feature splits differ from the verified Notebook 11 counts")
    validation = xgb.QuantileDMatrix(
        august[features], label=august["total_pickups"], ref=training, enable_categorical=True,
    )
    if args.sweep:
        configurations = [
            ("reg:tweedie", {"tweedie_variance_power": power}) for power in (1.2, 1.5, 1.8)
        ]
        evaluation_matrix, evaluation_frame, split = validation, august, "august"
    else:
        if not args.smoke and len(september) != COUNTS[2]:
            raise ValueError("The September split differs from the verified Notebook 11 count")
        configurations = [("reg:squarederror", {}), ("reg:tweedie", {"tweedie_variance_power": 1.5})]
        if args.power is not None:
            configurations = [("reg:tweedie", {"tweedie_variance_power": args.power})]
        evaluation_matrix = xgb.QuantileDMatrix(september[features], ref=training, enable_categorical=True)
        evaluation_frame, split = september, "september"

    results = {}
    for objective, overrides in configurations:
        name = f"power={overrides['tweedie_variance_power']}" if args.sweep else objective
        print(f"Training {name}", flush=True)
        model = xgb.train(
            {**settings, **overrides, "objective": objective},
            training,
            num_boost_round=3 if args.smoke else 1000,
            evals=[(validation, "august")],
            early_stopping_rounds=50,
            verbose_eval=25,
        )
        predicted = predict(model, evaluation_matrix)
        results[name] = {
            "trees": model.best_iteration + 1,
            "august_early_stopping_mae": model.best_score,
            split: score(predicted, evaluation_frame),
        }
        if args.export_dir is not None:
            args.export_dir.mkdir(parents=True, exist_ok=False)
            model[:model.best_iteration + 1].save_model(args.export_dir / "model.ubj")
            keys = ["location_id", "forecast_origin_utc", "forecast_horizon"]
            export = evaluation_frame[keys].assign(predicted_pickups=predicted)
            export.to_parquet(args.export_dir / "september_pickups.parquet", index=False)
            metadata = {**results[name], "power": args.power, "weekly_mstl": args.mstl}
            (args.export_dir / "metrics.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
