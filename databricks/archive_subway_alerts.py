# Databricks notebook source
"""Store the official subway alert feed as received for causal research."""

import hashlib
from datetime import datetime, timezone
from urllib.request import Request, urlopen


SOURCE = "https://api-endpoint.mta.info/Dataservice/mtagtfsfeeds/camsys%2Fsubway-alerts"
TABLE = "workspace.nyc_mobility_digital_twin.subway_alert_snapshots"
MAX_BYTES = 8 * 1024 * 1024

request = Request(SOURCE, headers={"Accept": "application/x-protobuf, application/octet-stream"})
with urlopen(request, timeout=30) as response:
    payload = response.read(MAX_BYTES + 1)
    content_type = response.headers.get_content_type()
    last_modified = response.headers.get("Last-Modified")
    collected_at = datetime.now(timezone.utc)

# A GTFS-Realtime FeedMessage starts with its length-delimited header.
if len(payload) > MAX_BYTES or not payload.startswith(b"\x0a") or len(payload) < 3:
    raise ValueError(f"Unexpected subway alert response: {content_type}, {len(payload)} bytes")

# Repeated payloads at different collection times document observed coverage.
sha256 = hashlib.sha256(payload).hexdigest()
spark.conf.set("spark.sql.session.timeZone", "UTC")
spark.sql("CREATE SCHEMA IF NOT EXISTS workspace.nyc_mobility_digital_twin")
spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {TABLE} (
        collected_at_utc TIMESTAMP, source_url STRING, sha256 STRING,
        content_type STRING, source_last_modified STRING, payload BINARY
    ) USING DELTA
""")
snapshot = spark.createDataFrame(
    [(collected_at, SOURCE, sha256, content_type, last_modified, payload)],
    "collected_at_utc timestamp, source_url string, sha256 string, "
    "content_type string, source_last_modified string, payload binary",
)
snapshot.write.mode("append").saveAsTable(TABLE)
archive = spark.table(TABLE)
persisted = archive.where((archive["sha256"] == sha256) & (archive["collected_at_utc"] == collected_at))
assert persisted.count() == 1, "Expected one archived snapshot for this collection time"
dbutils.notebook.exit(f"Archived {len(payload):,} bytes at {collected_at.isoformat()} in {TABLE}")
