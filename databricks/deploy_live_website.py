# Databricks notebook source
"""Deploy the live forecast page and seed its public data feed."""

import base64
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, "/Workspace/Users/farhodibr@gmail.com/NYC Mobility Digital Twin")
from publish_website_forecast import github, publish

ROOT = Path("/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts")


def deploy_page(token):
    ref = github(token, "/git/ref/heads/gh-pages")
    head = ref["object"]["sha"]
    commit = github(token, f"/git/commits/{head}")
    index = github(token, "/contents/index.html?ref=gh-pages")
    current_index = base64.b64decode(index["content"]).decode()
    files = {name: (ROOT / "website_source" / name).read_text(encoding="utf-8")
             for name in ("live.html", "live.css", "live.js")}
    if 'href="live.html"' not in current_index:
        anchor = '<div class="topbar-right">'
        if current_index.count(anchor) != 1:
            raise ValueError("Could not locate the live-link insertion point")
        files["index.html"] = current_index.replace(
            anchor, anchor + '<a class="text-button" href="live.html">Live forecast</a>', 1,
        )
    tree = github(token, "/git/trees", method="POST", payload={
        "base_tree": commit["tree"]["sha"],
        "tree": [{"path": name, "mode": "100644", "type": "blob", "content": value}
                 for name, value in files.items()],
    })
    if tree["sha"] == commit["tree"]["sha"]:
        return head
    updated = github(token, "/git/commits", method="POST", payload={
        "message": "Add live NYC mobility forecast page", "tree": tree["sha"], "parents": [head],
    })
    github(token, "/git/refs/heads/gh-pages", method="PATCH", payload={"sha": updated["sha"], "force": False})
    return updated["sha"]


def latest_feed():
    paths = []
    for path in (ROOT / "forecast_runs").glob("*/manifest.json"):
        meta = json.loads(path.read_text())
        if meta.get("website_feed") and meta.get("predictions") == 6288:
            paths.append((pd.Timestamp(meta["issued_at_utc"]), Path(meta["website_feed"])))
    if not paths:
        raise ValueError("No complete website forecast is available")
    return max(paths)[1]


if "dbutils" in globals():
    token = dbutils.secrets.get(scope="nyc-mobility-forecast", key="github-pages-write-token")
    seed = publish(token, latest_feed())
    page = deploy_page(token)
    dbutils.notebook.exit(json.dumps({"feed": seed, "page_commit": page}))
