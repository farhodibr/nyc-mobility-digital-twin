# Databricks notebook source
"""Publish the previous New York calendar month's live forecasts to Hugging Face."""

import json
import tempfile
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
from huggingface_hub import CommitOperationAdd, HfApi

ROOT = Path("/Volumes/workspace/nyc_mobility_digital_twin/forecast_artifacts/forecast_runs")
REPO = "glavvrach79/nyc-mobility-digital-twin"


def complete_runs(root, month):
    by_origin = {}
    for path in root.glob("*/manifest.json"):
        manifest = json.loads(path.read_text())
        origin = pd.Timestamp(manifest["origin_utc"]).tz_convert("America/New_York")
        if origin.strftime("%Y-%m") != month or manifest["predictions"] != 6288:
            continue
        directory = path.parent
        if not all((directory / name).is_file() for name in ("features.parquet", "forecasts.parquet")):
            raise ValueError(f"Missing data for completed forecast {directory.name}")
        issue = pd.Timestamp(manifest["issued_at_utc"])
        if origin not in by_origin or issue > by_origin[origin][0]:
            by_origin[origin] = (issue, directory)
    return [by_origin[origin][1] for origin in sorted(by_origin)]


def combine(runs, name, output):
    first = pq.ParquetFile(runs[0] / name)
    with pq.ParquetWriter(output, first.schema_arrow, compression="zstd") as writer:
        for directory in runs:
            source = pq.ParquetFile(directory / name)
            if source.metadata.num_rows != 1572:
                raise ValueError(f"Incomplete forecast partition: {directory.name}/{name}")
            for batch in source.iter_batches():
                writer.write_batch(batch)


def main():
    dbutils.widgets.text("month", "")
    dbutils.widgets.text("dry_run", "true")
    dbutils.widgets.text("verify_access", "false")
    if dbutils.widgets.get("verify_access") == "true":
        api = HfApi(token=dbutils.secrets.get(scope="nyc-mobility-forecast", key="huggingface-write-token"))
        identity = api.whoami()
        info = api.dataset_info(REPO, token=api.token)
        dbutils.notebook.exit(json.dumps({
            "account": identity.get("name"), "dataset": info.id,
            "token_role": identity.get("auth", {}).get("accessToken", {}).get("role"),
        }))
        return
    previous = pd.Timestamp.now(tz="America/New_York").tz_localize(None).to_period("M") - 1
    month = dbutils.widgets.get("month") or str(previous)
    if month != str(pd.Period(month, freq="M")):
        raise ValueError("Use YYYY-MM for the forecast month")
    runs = complete_runs(ROOT, month)
    if not runs:
        dbutils.notebook.exit(json.dumps({"month": month, "status": "no forecasts"}))
        return
    prefix = f"data/live_forecasts/month={month}"
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        for name in ("features.parquet", "forecasts.parquet"):
            combine(runs, name, directory / name)
        summary = {
            "month": month, "timezone": "America/New_York",
            "hourly_batches": len(runs), "zone_horizon_rows": len(runs) * 1572,
            "source_runs": [
                {key: manifest[key] for key in ("origin_utc", "issued_at_utc", "weather_run_utc",
                                                "mstl_source_week_utc", "predictions")}
                for run in runs
                for manifest in [json.loads((run / "manifest.json").read_text())]
            ],
        }
        (directory / "manifest.json").write_text(json.dumps(summary, indent=2))
        dry_run = dbutils.widgets.get("dry_run") == "true"
        if not dry_run:
            api = HfApi(token=dbutils.secrets.get(scope="nyc-mobility-forecast", key="huggingface-write-token"))
            if not api.file_exists(REPO, f"{prefix}/manifest.json", repo_type="dataset"):
                commit = api.create_commit(
                    repo_id=REPO, repo_type="dataset", commit_message=f"Archive live forecasts for {month}",
                    operations=[
                        CommitOperationAdd(path_in_repo=f"{prefix}/{name}", path_or_fileobj=directory / name)
                        for name in ("forecasts.parquet", "features.parquet", "manifest.json")
                    ],
                )
                summary["commit_url"] = commit.commit_url
            else:
                summary["status"] = "already published"
        report = {key: value for key, value in summary.items() if key != "source_runs"}
        report["dry_run"] = dry_run
    dbutils.notebook.exit(json.dumps(report))


if "dbutils" in globals():
    main()
