# Databricks notebook source
"""Publish the completed hourly forecast to a dedicated GitHub data branch."""

import base64
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pandas as pd

REPO = "https://api.github.com/repos/farhodibr/nyc-mobility-digital-twin"
BRANCH = "live-feed"


def github(token, path, *, method="GET", payload=None):
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
               "X-GitHub-Api-Version": "2022-11-28"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    request = Request(REPO + path, method=method, headers=headers, data=data)
    try:
        with urlopen(request, timeout=30) as response:
            return json.load(response)
    except HTTPError as error:
        if method == "GET" and error.code == 404:
            return None
        raise RuntimeError(f"GitHub {method} returned HTTP {error.code} for {path}") from None


def publish(token, feed_path):
    content = feed_path.read_bytes()
    feed = json.loads(content)
    if len(feed["forecasts"]) != 1572 or feed["zones"] != 262 or feed["horizons"] != 6:
        raise ValueError("Refusing to replace the public feed with an incomplete forecast")
    if github(token, f"/git/ref/heads/{BRANCH}") is None:
        page_ref = github(token, "/git/ref/heads/gh-pages")
        if page_ref is None:
            raise RuntimeError("GitHub Pages branch is unavailable")
        github(token, "/git/refs", method="POST",
               payload={"ref": f"refs/heads/{BRANCH}", "sha": page_ref["object"]["sha"]})
    endpoint = "/contents/latest.json"
    prior = github(token, f"{endpoint}?ref={BRANCH}")
    update = {"message": f"Publish NYC forecast {feed['forecast_origin_utc']}",
              "content": base64.b64encode(content).decode(), "branch": BRANCH}
    if prior:
        existing = json.loads(base64.b64decode(prior["content"]))
        if pd.Timestamp(existing["issued_at_utc"]) >= pd.Timestamp(feed["issued_at_utc"]):
            return {"status": "already current", "issued_at_utc": existing["issued_at_utc"]}
        update["sha"] = prior["sha"]
    result = github(token, endpoint, method="PUT", payload=update)
    return {"status": "published", "commit": result["commit"]["sha"], "issued_at_utc": feed["issued_at_utc"]}


if "dbutils" in globals():
    dbutils.widgets.text("website_feed", "")
    path = dbutils.widgets.get("website_feed")
    if not path:
        raise ValueError("Supply the JSON path from the completed hourly forecast")
    token = dbutils.secrets.get(scope="nyc-mobility-forecast", key="github-pages-write-token")
    dbutils.notebook.exit(json.dumps(publish(token, Path(path.removeprefix("dbfs:")))))
