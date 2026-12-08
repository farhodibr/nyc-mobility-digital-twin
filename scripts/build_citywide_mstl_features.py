"""Cache weekly MSTL components or daily citywide MSTL trend snapshots."""

import argparse
import json
import os
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from datetime import timedelta
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

NY = "America/New_York"
ZONES = range(2, 264)
PERIODS = (24, 168)
WINDOWS = (11, 15)
LOOKBACK_HOURS = 16 * 7 * 24
AVAILABILITY_HOURS = 3
COMPONENTS = ["mstl_trend", "mstl_daily", "mstl_weekly"]


def build_zone(
    task: tuple[int, np.ndarray, np.ndarray], trend_only: bool = False, log_counts: bool = False,
) -> tuple[int, np.ndarray]:
    """Return trend, daily and weekly contributions at all 168 phases per cutoff."""
    from statsmodels.tsa.seasonal import MSTL

    zone, counts, last_positions = task
    if log_counts:
        counts = np.log1p(counts)
    result = np.empty((len(last_positions), 1, 1) if trend_only else (len(last_positions), 168, 3))
    for i, last in enumerate(last_positions):
        window = counts[last + 1 - LOOKBACK_HOURS:last + 1]
        if len(window) != LOOKBACK_HOURS:
            raise ValueError(f"Zone {zone} has an incomplete lookback at position {last}.")
        series = pd.Series(window)
        fit = MSTL(
            series, periods=PERIODS, windows=WINDOWS, stl_kwargs={"robust": False},
        ).fit()
        result[i, :, 0] = fit.trend.iloc[-1]
        if trend_only:
            continue
        result[i, :, 1] = np.tile(fit.seasonal["seasonal_24"].iloc[-24:].to_numpy(), 7)
        result[i, :, 2] = fit.seasonal["seasonal_168"].iloc[-168:].to_numpy()
    if not np.isfinite(result).all():
        raise ValueError(f"Nonfinite MSTL feature for zone {zone}.")
    return zone, result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--targets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--first-origin", default="2026-04-01")
    parser.add_argument("--end-origin", default="2026-09-01")
    parser.add_argument("--reuse", type=Path, action="append")
    parser.add_argument("--daily-trend", action="store_true")
    parser.add_argument("--log-counts", action="store_true", help="Fit MSTL to log1p pickup counts")
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    if args.log_counts and args.reuse:
        parser.error("--log-counts requires building new snapshots")
    if args.output.exists():
        raise FileExistsError(args.output)
    args.output.parent.mkdir(parents=True, exist_ok=True)

    first_origin = pd.Timestamp(args.first_origin, tz=NY).tz_convert("UTC")
    end_origin = pd.Timestamp(args.end_origin, tz=NY).tz_convert("UTC")
    first_monday = first_origin.normalize() - timedelta(days=first_origin.weekday())
    components = COMPONENTS[:1] if args.daily_trend else COMPONENTS
    phases = range(1 if args.daily_trend else 168)
    if args.daily_trend:
        all_cutoffs = pd.date_range(first_origin.normalize(), end_origin.normalize(), freq="D", inclusive="left")
    else:
        all_cutoffs = pd.date_range(first_monday, end_origin, freq="W-MON", inclusive="left")
    reused = pd.concat([pd.read_parquet(path) for path in args.reuse], ignore_index=True) if args.reuse else pd.DataFrame()
    if args.reuse:
        reused = reused.loc[
            reused["snapshot_utc"].isin(all_cutoffs) & reused["mstl_phase"].isin(phases),
            ["snapshot_utc", "mstl_phase", "location_id", *components],
        ].drop_duplicates()
        if not reused.groupby("snapshot_utc").size().eq(len(ZONES) * len(phases)).all():
            raise ValueError("The existing snapshot cache contains incomplete cutoffs.")
    cutoffs = all_cutoffs.difference(reused["snapshot_utc"].unique()) if args.reuse else all_cutoffs
    if cutoffs.empty:
        raise ValueError("The requested range already exists in the cache.")
    last_observed = cutoffs - timedelta(hours=AVAILABILITY_HOURS)
    first_observed = last_observed[0] - timedelta(hours=LOOKBACK_HOURS - 1)
    observed_index = pd.date_range(first_observed, last_observed[-1], freq="h")
    last_positions = observed_index.get_indexer(last_observed)
    assert (last_positions >= LOOKBACK_HOURS - 1).all()
    local_start = first_observed.tz_convert(NY).tz_localize(None).to_pydatetime()
    local_end = last_observed[-1].tz_convert(NY).tz_localize(None).to_pydatetime()

    with duckdb.connect() as con:
        hours = con.execute(
            "SELECT hour, location_id, trips FROM read_parquet(?) WHERE hour BETWEEN ? AND ?",
            [str(args.targets), local_start, local_end],
        ).df()
    hours["utc"] = hours["hour"].dt.tz_localize(
        NY, ambiguous="NaT", nonexistent="NaT",
    ).dt.tz_convert("UTC")
    hours = hours.dropna(subset=["utc"])
    missing = observed_index[~observed_index.isin(hours["utc"])]
    local = observed_index.tz_convert(NY).tz_localize(None)
    repeated = observed_index[local.duplicated(keep=False)]
    if not missing.isin(repeated).all():
        raise ValueError("Historical pickup aggregates omit a citywide hour.")
    counts = hours.loc[hours["location_id"].isin(ZONES)].pivot(
        index="utc", columns="location_id", values="trips",
    ).reindex(index=observed_index, columns=ZONES).fillna(0)
    # TLC's local timestamps cannot distinguish the two fall-back hours.
    # Use the same UTC hour one week earlier, which was already observable.
    if len(missing):
        reference = missing - timedelta(weeks=1)
        if not reference.isin(observed_index.difference(missing)).all():
            raise ValueError("A fall-back hour has no eligible prior-week reference.")
        counts.loc[missing] = counts.loc[reference].to_numpy()

    # Keep each worker single-threaded inside numerical libraries.
    for key in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ[key] = "1"
    tasks = [(zone, counts[zone].to_numpy(), last_positions) for zone in ZONES]
    index = pd.MultiIndex.from_product(
        [cutoffs, phases], names=["snapshot_utc", "mstl_phase"],
    )
    checkpoint = args.output.with_suffix(".checkpoints")
    checkpoint.mkdir(exist_ok=True)
    frames = [reused] if args.reuse else []
    remaining = []
    for task in tasks:
        zone = task[0]
        shard = checkpoint / f"zone_{zone}.parquet"
        if shard.exists():
            cached = pd.read_parquet(shard)
            expected = pd.MultiIndex.from_frame(cached[["snapshot_utc", "mstl_phase"]])
            if not cached["location_id"].eq(zone).all() or not expected.equals(index):
                raise ValueError(f"Checkpoint for zone {zone} belongs to a different range.")
            frames.append(cached)
        else:
            remaining.append(task)
    print(f"Building {len(remaining)} zones across {len(cutoffs)} new cutoffs.", flush=True)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = [pool.submit(build_zone, task, args.daily_trend, args.log_counts) for task in remaining]
        for i, future in enumerate(as_completed(futures), start=1):
            zone, result = future.result()
            frame = pd.DataFrame(
                result.reshape(-1, len(components)), index=index, columns=components, dtype="float32",
            ).assign(location_id=zone).reset_index()
            shard = checkpoint / f"zone_{zone}.parquet"
            temporary = shard.with_suffix(".part")
            frame.to_parquet(temporary, index=False)
            temporary.replace(shard)
            frames.append(frame)
            if i == 1 or i % 20 == 0:
                print(f"Built {i}/{len(remaining)} remaining zones.", flush=True)
    data = pd.concat(frames, ignore_index=True)
    keys = ["location_id", "snapshot_utc", "mstl_phase"]
    if len(data) != len(ZONES) * len(all_cutoffs) * len(phases) or data.duplicated(keys).any():
        raise ValueError("Citywide feature keys are incomplete or duplicated.")
    with tempfile.TemporaryDirectory(dir=args.output.parent) as staging:
        partial = Path(staging) / args.output.name
        with duckdb.connect() as con:
            con.register("snapshots", data)
            con.table("snapshots").write_parquet(str(partial), compression="zstd")
        partial.replace(args.output)
    print(json.dumps({
        "zones": len(ZONES), "cutoffs": len(all_cutoffs), "new_cutoffs": len(cutoffs),
        "new_fits": len(remaining) * len(cutoffs),
        "fall_back_hours_filled_from_prior_week": [hour.isoformat() for hour in missing],
        "feature_rows": len(data), "last_observed_utc": last_observed[-1].isoformat(),
        "output": str(args.output),
    }), flush=True)


if __name__ == "__main__":
    main()
