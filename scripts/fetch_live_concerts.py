# Databricks notebook source
"""Retrieve upcoming New York City music events from Ticketmaster."""

import json
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

URL = "https://app.ticketmaster.com/discovery/v2/events.json"


def fetch_concerts(api_key, start, end):
    """Return event and venue identifiers with confirmed UTC start times."""
    params = {
        "apikey": api_key,
        "countryCode": "US",
        "latlong": "40.75,-73.98",
        "radius": 25,
        "unit": "miles",
        "classificationName": "music",
        "startDateTime": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "endDateTime": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "size": 100,
        "sort": "date,asc",
    }
    events = {}
    page = 0
    while True:
        try:
            with urlopen(f"{URL}?{urlencode({**params, 'page': page})}", timeout=20) as response:
                payload = json.load(response)
        except HTTPError as error:
            raise RuntimeError(f"Ticketmaster Discovery API returned HTTP {error.code}") from None
        except (URLError, TimeoutError, OSError):
            raise RuntimeError("Ticketmaster Discovery API request failed") from None

        for event in payload.get("_embedded", {}).get("events", []):
            dates = event["dates"]
            start_at = dates["start"].get("dateTime")
            if not start_at or dates.get("status", {}).get("code") in {"canceled", "cancelled", "postponed", "rescheduled"}:
                continue
            end = dates.get("end") or {}
            for venue in event.get("_embedded", {}).get("venues", []):
                events[event["id"], venue["id"]] = {
                    "event_id": event["id"], "name": event["name"], "start_at_utc": start_at,
                    "end_at_utc": end.get("dateTime"),
                    "end_local_date": end.get("localDate"),
                    "end_local_time": end.get("localTime"),
                    "end_approximate": end.get("approximate"),
                    "end_no_specific_time": end.get("noSpecificTime"),
                    "venue_timezone": venue.get("timezone") or dates.get("timezone"),
                    "venue_id": venue["id"], "venue": venue["name"], **{
                        field: venue.get("location", {}).get(field) for field in ("latitude", "longitude")
                    },
                }
        page += 1
        if page >= payload["page"]["totalPages"]:
            return list(events.values())


def main():
    api_key = dbutils.secrets.get(scope="nyc-mobility-forecast", key="ticketmaster-api-key").strip()
    if not api_key:
        raise ValueError("The Ticketmaster API key is empty")
    now = datetime.now(timezone.utc)
    events = fetch_concerts(api_key, now - timedelta(hours=6), now + timedelta(days=2))
    snapshot = {"fetched_at_utc": now.isoformat(), "event_count": len(events), "events": events}
    archive = "dbfs:/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts/concert_snapshots"
    archive_path = f"{archive}/{now:%Y/%m/%d}/{now:%H%M%S_%f}.json"
    dbutils.fs.mkdirs(archive_path.rsplit("/", 1)[0])
    if not dbutils.fs.put(archive_path, json.dumps(snapshot), overwrite=False):
        raise RuntimeError("Ticketmaster concert snapshot could not be saved")
    dbutils.notebook.exit(json.dumps({**snapshot, "archive_path": archive_path}))


if "dbutils" in globals():
    main()
