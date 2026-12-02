"""Look up the results exported from the subway causal analysis notebook."""

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


INCIDENT_PATH = Path(__file__).resolve().parents[1] / "website" / "dist" / "subway_incidents.json"
SOURCE = "notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb"


def get_subway_incident(incident_id: int | None = None, local_date: str = "") -> dict:
    if incident_id is None and not local_date:
        return {"error": "Provide an incident ID or its New York date (YYYY-MM-DD)."}
    if not INCIDENT_PATH.is_file():
        return {"error": "The matched incident results have not been exported yet."}

    rows = json.loads(INCIDENT_PATH.read_text(encoding="utf-8"))
    new_york = ZoneInfo("America/New_York")
    matches = []
    for row in rows:
        if incident_id is not None and row["event_id"] != incident_id:
            continue
        start = datetime.fromisoformat(row["incident_start"]).astimezone(new_york)
        if local_date and start.date().isoformat() != local_date:
            continue
        matches.append({**row, "incident_start": start.isoformat()})

    if not matches:
        return {"error": "No matching incident was found in the study's matched sample."}

    return {
        "results_by_episode_and_taxi_zone": matches,
        "interpretation": (
            "Observed pickups are hourly averages during the measured disruption. "
            "The adjusted contrast compares the before-to-during change with matched zones "
            "after the notebook's adjustments. The study-wide confidence interval does not "
            "apply to individual incidents."
        ),
        "source": SOURCE,
    }
