"""Build a month of replay training rows using the existing July feature contract."""

import argparse
import json
import tempfile
from datetime import timedelta
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from build_july_dataset import KEYS, expand_weather, pilot, select_weather, weather_index

NY = "America/New_York"


def build(month: str, snapshot: Path, targets: Path, output: Path) -> None:
    period = pd.Period(month, freq="M")
    start, end = period.start_time, (period + 1).start_time
    first_history_hour = start - timedelta(hours=336)
    schema_file = next(
        (snapshot / "gold/production_model").rglob("production_features_202606.parquet")
    )
    schema = pq.ParquetFile(schema_file).schema_arrow.remove_metadata()
    mapping_file = next((snapshot / "silver").rglob("nyc_weather_request_class_manifest.parquet"))
    mapping = pd.read_parquet(mapping_file)
    zones = mapping["location_id"].sort_values()
    if zones.tolist() != list(range(1, 264)):
        raise ValueError("The existing feature contract requires zone IDs 1 through 263.")

    # Match the July replay policy of keeping all six targets in the same month.
    origins = pd.date_range(start, end - timedelta(hours=7), freq="h", tz=NY).tz_convert("UTC")
    selections, documents = select_weather(origins, weather_index())
    frame, _ = expand_weather(selections, documents, mapping)
    if len(frame) != len(origins) * 6 * len(zones) or frame.duplicated(KEYS).any():
        raise ValueError("Unexpected origin, horizon, or zone coverage.")
    if not frame["selected_run_available_utc"].le(frame["forecast_origin_utc"]).all():
        raise ValueError("An archived weather run was selected before its assumed availability.")

    observed = pd.read_parquet(
        targets, columns=["hour", "location_id", "trips"],
        filters=[("hour", ">=", first_history_hour), ("hour", "<", end)],
    )
    observed_hours = pd.DatetimeIndex(observed["hour"].unique())
    hours = pd.date_range(first_history_hour, end, freq="h", inclusive="left")
    if not hours.isin(observed_hours).all():
        raise ValueError("Trip aggregates omit at least one hour across the whole city.")
    lookup = observed.set_index(["hour", "location_id"])["trips"]
    if not lookup.index.is_unique:
        raise ValueError("Trip aggregates contain duplicate zone-hours.")
    for lag in (24, 168, 336):
        source = frame["target_hour_local"] - timedelta(hours=lag)
        available_utc = source.dt.tz_localize(NY).dt.tz_convert("UTC")
        if not available_utc.lt(frame["forecast_origin_utc"]).all():
            raise ValueError("Pickup lag is later than its forecast origin.")
        keys = pd.MultiIndex.from_arrays([source, frame["location_id"]])
        frame[f"pickup_lag_{lag}"] = lookup.reindex(keys, fill_value=0).to_numpy()
    target_keys = pd.MultiIndex.from_frame(frame[["target_hour_local", "location_id"]])
    frame["total_pickups"] = lookup.reindex(target_keys, fill_value=0).to_numpy()
    frame["is_ambiguous_dst_target"] = False
    definitions, functions = pilot.notebook_definitions()
    sports, concerts = pilot.event_keys(
        definitions, functions,
        sports_start=(start - timedelta(days=1)).date().isoformat(),
        sports_end=end.date().isoformat(),
    )
    context = pilot.add_context(
        frame[["target_hour_local", "location_id"]].drop_duplicates(),
        sports, concerts, definitions["unofficial_holidays_days"],
    )
    frame = frame.merge(context, on=["target_hour_local", "location_id"], validate="many_to_one")
    if set(frame) != set(schema.names):
        raise ValueError("The feature names differ from the June production schema.")
    result = pa.Table.from_pandas(frame[schema.names], schema=schema, preserve_index=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as staging:
        partial = Path(staging) / output.name
        pq.write_table(result, partial, compression="zstd")
        partial.replace(output)
    print(json.dumps({
        "month": month, "rows": len(frame), "origins": len(origins),
        "weather_fallback_rows": int(frame["is_fallback_weather_run"].sum()),
        "incomplete_weather_rows": int(frame["weather_forecast_has_missing"].sum()),
        "sport_rows": int(frame["is_post_game_demand"].sum()),
        "concert_rows": int(frame["is_wide_concert_window"].sum()),
        "output": str(output),
    }), flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("month")
    parser.add_argument("--snapshot-data", type=Path, required=True)
    parser.add_argument("--targets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.month, args.snapshot_data, args.targets, args.output)


if __name__ == "__main__":
    main()
