# Databricks notebook source
"""Fetch ESPN schedules and reproduce the trained post-game demand flags."""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from urllib.request import urlopen

import pandas as pd

LEAGUES = {
    "basketball/nba": ({"18": 186, "17": 181}, timedelta(hours=2, minutes=15)),
    "hockey/nhl": ({"13": 186}, timedelta(hours=2, minutes=30)),
    "baseball/mlb": ({"10": 247, "21": 93}, timedelta(hours=2, minutes=40)),
}
LOCAL_TZ = "America/New_York"


def scoreboard(league, day):
    query = urlencode({"dates": f"{day:%Y%m%d}", "limit": 100})
    url = f"https://site.api.espn.com/apis/site/v2/sports/{league}/scoreboard?{query}"
    with urlopen(url, timeout=20) as response:
        return json.load(response)["events"]


def fetch_sports(start, end):
    """Return scheduled home games at the venues covered by training."""
    first = pd.Timestamp(start).tz_convert(LOCAL_TZ) - pd.Timedelta(days=1)
    last = pd.Timestamp(end).tz_convert(LOCAL_TZ)
    days = pd.date_range(first.normalize(), last.normalize(), freq="D")
    requests = [(league, day) for league in LEAGUES for day in days]
    with ThreadPoolExecutor(max_workers=6) as pool:
        responses = list(pool.map(lambda args: scoreboard(*args), requests))
    games = []
    for (league, _), events in zip(requests, responses):
        home_zones, runtime = LEAGUES[league]
        for event in events:
            for match in event["competitions"]:
                status = match.get("status", event.get("status", {})).get("type", {})
                if status.get("name") in {"STATUS_CANCELED", "STATUS_CANCELLED", "STATUS_POSTPONED",
                                          "STATUS_SUSPENDED", "STATUS_DELAYED"}:
                    continue
                home = next((team for team in match["competitors"] if team["homeAway"] == "home"), None)
                if home is None or str(home["id"]) not in home_zones or match.get("neutralSite", False):
                    continue
                game_start = pd.to_datetime(match["date"], utc=True)
                estimated_end = game_start + runtime
                games.append({
                    "game_id": str(match["id"]), "league": league, "name": event["name"],
                    "home_team_id": str(home["id"]), "location_id": home_zones[str(home["id"])],
                    "venue": match.get("venue", {}).get("fullName"),
                    "start_at_utc": game_start.isoformat(), "estimated_end_at_utc": estimated_end.isoformat(),
                })
    return games


def add_sports_window(batch, games):
    """Flag each target-hour bucket overlapping the hour after estimated game end."""
    targets = pd.to_datetime(batch["target_hour_utc"], utc=True)
    if targets.isna().any():
        raise ValueError("Sports flags require valid forecast target hours")
    keys = set()
    for game in games:
        end = pd.to_datetime(game["estimated_end_at_utc"], utc=True)
        if pd.isna(end):
            raise ValueError(f"Game {game['game_id']} has no estimated end")
        for hour in pd.date_range(end.floor("h"), end + pd.Timedelta(hours=1), freq="h", inclusive="left"):
            keys.add((game["location_id"], hour))
    return batch.assign(is_post_game_demand=[key in keys for key in zip(batch["location_id"], targets)])


if "dbutils" in globals():
    now = datetime.now(timezone.utc)
    games = fetch_sports(now, now + timedelta(hours=7))
    snapshot = {"fetched_at_utc": now.isoformat(), "source": "ESPN", "games": games}
    archive = "dbfs:/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts/sports_snapshots"
    path = f"{archive}/{now:%Y/%m/%d}/{now:%H%M%S_%f}.json"
    dbutils.fs.mkdirs(path.rsplit("/", 1)[0])
    if not dbutils.fs.put(path, json.dumps(snapshot), overwrite=False):
        raise RuntimeError("ESPN sports snapshot could not be saved")
    dbutils.notebook.exit(json.dumps({**snapshot, "archive_path": path}))
