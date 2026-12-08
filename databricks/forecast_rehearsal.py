# Databricks notebook source
"""Validate and record saved July forecasts in an isolated rehearsal table."""

import json

from pyspark.sql import functions as F

dbutils.widgets.text("forecast_rows", "[]")
rows = json.loads(dbutils.widgets.get("forecast_rows"))
if not isinstance(rows, list) or not rows:
    raise ValueError("Supply a nonempty JSON array of saved forecast rows.")

table = "workspace.nyc_mobility_digital_twin.july_forecast_rehearsal"
keys = ["issued_at_utc", "zone_id", "horizon", "target", "model_version"]
targets = {"pickup_count", "median_wait_minutes", "base_fare_per_mile", "base_fare_per_minute"}
spark.conf.set("spark.sql.session.timeZone", "UTC")
forecasts = spark.createDataFrame(
    rows,
    "issued_at_utc string, target_at_utc string, zone_id int, horizon int, "
    "target string, model_version string, prediction double",
).withColumn("issued_at_utc", F.to_timestamp("issued_at_utc")).withColumn(
    "target_at_utc", F.to_timestamp("target_at_utc")
)
invalid = (
    F.col("issued_at_utc").isNull()
    | F.col("target_at_utc").isNull()
    | (F.col("target_at_utc").cast("long") - F.col("issued_at_utc").cast("long") != F.col("horizon") * 3600)
    | ~F.coalesce(F.col("zone_id").between(2, 263), F.lit(False))
    | ~F.coalesce(F.col("horizon").between(1, 6), F.lit(False))
    | ~F.coalesce(F.col("target").isin(sorted(targets)), F.lit(False))
    | (F.length(F.trim(F.coalesce("model_version", F.lit("")))) == 0)
    | F.col("prediction").isNull()
    | F.isnan("prediction")
    | (F.abs(F.col("prediction")) == float("inf"))
    | (F.col("prediction") < 0)
)
if forecasts.where(invalid).limit(1).count():
    raise ValueError("Invalid timestamp, zone, horizon, target, model version, or prediction.")
if forecasts.groupBy(*keys).count().where("count > 1").limit(1).count():
    raise ValueError("Duplicate forecast records.")
if forecasts.groupBy("issued_at_utc", "zone_id").agg(
    F.countDistinct("horizon", "target").alias("forecast_pairs")
).where("forecast_pairs != 24").limit(1).count():
    raise ValueError("The rehearsal requires all six horizons across all four targets.")

spark.sql("CREATE SCHEMA IF NOT EXISTS workspace.nyc_mobility_digital_twin")
spark.sql(f"""
    CREATE TABLE IF NOT EXISTS {table} (
        issued_at_utc TIMESTAMP NOT NULL, target_at_utc TIMESTAMP NOT NULL,
        zone_id INT NOT NULL, horizon INT NOT NULL, target STRING NOT NULL,
        model_version STRING NOT NULL, prediction DOUBLE NOT NULL
    ) USING DELTA
""")
forecasts.createOrReplaceTempView("rehearsal_forecasts")
join = " AND ".join(f"saved.{column} = incoming.{column}" for column in keys)
conflicts = spark.sql(f"""
    SELECT 1 FROM {table} saved INNER JOIN rehearsal_forecasts incoming ON {join}
    WHERE saved.target_at_utc <> incoming.target_at_utc OR saved.prediction <> incoming.prediction
    LIMIT 1
""")
if conflicts.count():
    raise ValueError("A saved forecast differs from the incoming forecast for the same key.")
spark.sql(f"""
    MERGE INTO {table} saved USING rehearsal_forecasts incoming ON {join}
    WHEN NOT MATCHED THEN INSERT *
""")
persisted = spark.table(table).join(forecasts.select(*keys), keys, "inner")
if persisted.count() != len(rows):
    raise ValueError("Saved forecast count differs from the submitted batch.")
counts = {row["target"]: row["count"] for row in persisted.groupBy("target").count().collect()}
dbutils.notebook.exit(json.dumps({"table": table, "rows": len(rows), "targets": counts}))
