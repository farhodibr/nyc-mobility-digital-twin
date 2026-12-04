import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DATA_PATH = (
    Path(__file__).resolve().parents[1]
    / "website" / "dist" / "july-forecasts.json"
)


def get_pickup_forecast(zone_id: int, issued_at: str, horizon: int) -> dict:

    """Look up a saved July or September 2026 pickup forecast for a numeric taxi zone ID.

    Args:
        zone_id: Numeric NYC taxi zone ID.
        issued_at: New York issue time as YYYY-MM-DDTHH:MM:SS without a UTC offset.
        horizon: Whole hours from issue time to target time, from 1 to 6.
    """

    new_york = ZoneInfo("America/New_York")
    issue = datetime.fromisoformat(issued_at)
    if issue.tzinfo is None:
        issue = issue.replace(tzinfo=new_york)
    else:
        issue = issue.astimezone(new_york)

    replay_files = {
        (2026, 7): "july-forecasts.json",
        (2026, 9): "september-forecasts.json",
    }
    filename = replay_files.get((issue.year, issue.month))
    if filename is None:
        raise ValueError("Forecasts are available for July and September 2026.")

    data = json.loads(DATA_PATH.with_name(filename).read_text(encoding="utf-8"))
    first_issue = datetime.fromisoformat(data["firstOriginUtc"])

    hour_index, remainder = divmod(issue - first_issue, timedelta(hours=1))
    if remainder or not 0 <= hour_index < data["originCount"]:
        raise ValueError("Choose an hourly issue time covered by the selected replay.")

    horizons = data["horizons"]
    if not 1 <= horizon <= horizons:
        raise ValueError(f"Choose a forecast horizon from 1 to {horizons} hours.")

    zone = next((row for row in data["zones"] if row["id"] == zone_id), None)
    if zone is None:
        raise ValueError(f"No replay forecast for taxi zone {zone_id}.")

    position = hour_index * horizons + (horizon - 1)
    target = issue + timedelta(hours=horizon)
    prediction = zone["original"][position]

    actuals_file = "replay-data.json" if issue.month == 7 else "september-replay-data.json"
    replay = json.loads(DATA_PATH.with_name(actuals_file).read_text(encoding="utf-8"))
    start = datetime.fromisoformat(replay["startLocal"])
    target_hour = (target.replace(tzinfo=None) - start) // timedelta(hours=1)

    actual = None
    if 0 <= target_hour < replay["hours"]:
        actual = replay["counts"][zone_id - 1][target_hour]

    return {
        "model_version": data.get("modelVersion", data.get("artifactId")),
        "forecast_model": ("XGBoost with weekly MSTL and Tweedie loss (power 1.2)"
                           if data.get("modelVersion") == "citywide_pickup_weekly_mstl_tweedie_12"
                           else "XGBoost" if issue.month == 7 else data.get("modelVersion")),
        "zone_id": zone_id,
        "issued_at": issue.isoformat(),
        "target_at": target.isoformat(),
        "predicted_completed_pickups": prediction,
        "actual_completed_pickups": actual,
        "absolute_error_pickups": round(abs(prediction - actual), 3)
        if actual is not None else None,
    }

def get_neighborhood_forecast(
    neighborhood: str, target_at: str, borough: str = ""
) -> dict:
    """Get the one-hour July or September 2026 forecast for a taxi-zone name.

    Args:
        neighborhood: Taxi-zone name, such as Coney Island.
        target_at: New York target hour as YYYY-MM-DDTHH:MM:SS, without an offset.
        borough: Optional borough to distinguish zones with the same name.
    """
    zones_path = DATA_PATH.with_name("replay-data.json")
    zones = json.loads(zones_path.read_text(encoding="utf-8"))["zones"]

    name = neighborhood.strip().casefold()
    borough_name = borough.strip().casefold()
    matches = [
        zone for zone in zones
        if zone["name"].casefold() == name
        and (not borough_name or zone["borough"].casefold() == borough_name)
    ]

    if not matches:
        return {"error": f"No taxi zone matched {neighborhood!r}. Try a specific zone name."}
    if len(matches) > 1:
        return {"error": f"More than one taxi zone matched {neighborhood!r}. Specify the borough."}

    issue = datetime.fromisoformat(target_at) - timedelta(hours=1)
    forecast = get_pickup_forecast(matches[0]["id"], issue.isoformat(), 1)
    return {**forecast, "neighborhood": matches[0]["name"], "horizon_hours": 1}
