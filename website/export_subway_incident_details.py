"""Join matched causal results to station metadata and measured loss bins."""

import argparse
import json
from pathlib import Path

import pandas as pd


DIST = Path(__file__).resolve().parent / "dist"
BIN_LENGTH = pd.Timedelta(minutes=15)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--stations-csv", type=Path, required=True)
    args = parser.parse_args()

    results = pd.read_json(DIST / "subway_incidents.json", convert_dates=False)
    pairs = results[["episode_key", "taxi_zone_id"]].drop_duplicates()
    station_names = pd.read_csv(
        args.stations_csv, usecols=["Complex ID", "Stop Name"], dtype=str
    ).dropna().groupby("Complex ID")["Stop Name"].agg(lambda names: " / ".join(sorted(set(names))))
    bridge = pd.read_parquet(
        args.run_dir / "station_complex_zone_bridge.parquet",
        columns=["station_complex_id", "LocationID"],
    ).rename(columns={"LocationID": "taxi_zone_id"}).drop_duplicates()
    bins = pd.read_parquet(
        args.run_dir / "attributed_bins.parquet",
        columns=["episode_key", "station_complex_id", "route_id", "direction", "bin_utc", "lost", "partial_lost"],
    )
    bins = bins.loc[(bins["lost"] | bins["partial_lost"]) & bins["episode_key"].isin(pairs["episode_key"])]
    bins = bins.merge(bridge, on="station_complex_id").merge(pairs, on=["episode_key", "taxi_zone_id"])

    station_details = {}
    keys = ["episode_key", "station_complex_id", "route_id", "direction"]
    for (episode, station, route, direction), group in bins.groupby(keys, dropna=False):
        times = group["bin_utc"].drop_duplicates().sort_values()
        spells = times.groupby(times.diff().ne(BIN_LENGTH).cumsum())
        windows = [
            [spell.iloc[0].isoformat(), (spell.iloc[-1] + BIN_LENGTH).isoformat()]
            for _, spell in spells
        ]
        station_details.setdefault(episode, []).append({
            "name": station_names.get(station, f"Station complex {station}"),
            "route": None if pd.isna(route) else route,
            "direction": None if pd.isna(direction) else direction,
            "taxi_zone_ids": sorted(int(zone) for zone in group["taxi_zone_id"].unique()),
            "windows": windows,
        })

    episodes = pd.read_parquet(
        args.run_dir / "disruption_episodes.parquet",
        columns=["episode_key", "onset_time", "end_time", "onset_day_ny", "primary_effect"],
    ).set_index("episode_key")
    output = {
        episode: {
            "local_date": str(episodes.loc[episode, "onset_day_ny"])[:10],
            "alert_start": episodes.loc[episode, "onset_time"].isoformat(),
            "alert_end": episodes.loc[episode, "end_time"].isoformat(),
            "effect": episodes.loc[episode, "primary_effect"],
            "stations": station_details.get(episode, []),
        }
        for episode in sorted(pairs["episode_key"].unique())
    }
    path = DIST / "subway_incident_details.json"
    path.write_text(json.dumps(output, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"Exported {len(output)} matched episodes to {path.name}")


if __name__ == "__main__":
    main()
