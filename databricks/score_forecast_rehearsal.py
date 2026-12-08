# Databricks notebook source
"""Score the saved July airport forecasts against observed TLC zone-hours."""

import json

from pyspark.sql import functions as F

dbutils.widgets.text("issued_at_utc", "")
dbutils.widgets.text("actual_rows", "[]")
issued_at = dbutils.widgets.get("issued_at_utc")
actual_rows = json.loads(dbutils.widgets.get("actual_rows"))
if not issued_at or not actual_rows:
    raise ValueError("Supply a forecast issue time and TLC actuals.")

schema = "workspace.nyc_mobility_digital_twin"
source = f"{schema}.july_forecast_rehearsal"
output = f"{schema}.july_forecast_rehearsal_scores"
spark.conf.set("spark.sql.session.timeZone", "UTC")
actuals = spark.createDataFrame(
    actual_rows, "target_at_utc string, zone_id int, target string, actual double, trip_weight long"
).withColumn("target_at_utc", F.to_timestamp("target_at_utc"))
actual_keys = ["target_at_utc", "zone_id", "target"]
if actuals.groupBy(*actual_keys).count().where("count > 1").limit(1).count():
    raise ValueError("TLC actuals must be unique by target hour, zone, and outcome.")

forecasts = spark.table(source).where(F.col("issued_at_utc") == F.to_timestamp(F.lit(issued_at)))
scored = forecasts.join(actuals, actual_keys, "left").withColumn("error", F.col("prediction") - F.col("actual"))
if scored.count() != len(actual_rows) or scored.where(
    F.col("actual").isNull() | F.isnan("actual") | (F.abs(F.col("actual")) == float("inf"))
    | (F.col("actual") < 0) | F.col("trip_weight").isNull() | (F.col("trip_weight") <= 0)
).limit(1).count():
    raise ValueError("The airport rehearsal requires one valid TLC actual per forecast.")

scored.createOrReplaceTempView("rehearsal_scored_batch")
spark.sql(f"CREATE TABLE IF NOT EXISTS {output} USING DELTA AS SELECT * FROM rehearsal_scored_batch WHERE FALSE")
keys = ["issued_at_utc", "zone_id", "horizon", "target", "model_version"]
match = " AND ".join(f"saved.{name} = batch.{name}" for name in keys)
conflicts = spark.sql(f"""
    SELECT 1 FROM {output} saved INNER JOIN rehearsal_scored_batch batch ON {match}
    WHERE saved.actual <> batch.actual OR saved.trip_weight <> batch.trip_weight
      OR saved.prediction <> batch.prediction OR saved.target_at_utc <> batch.target_at_utc
    LIMIT 1
""")
if conflicts.count():
    raise ValueError("Existing score differs for the same saved forecast key.")
spark.sql(f"""
    MERGE INTO {output} saved USING rehearsal_scored_batch batch ON {match}
    WHEN NOT MATCHED THEN INSERT *
""")
persisted = spark.table(output).join(scored.select(*keys), keys, "inner")
if persisted.count() != len(actual_rows):
    raise ValueError("Saved scoring row count differs from the matched batch.")

aggregations = [
    F.count("*").alias("rows"),
    F.round(F.avg(F.abs("error")), 4).alias("mae"),
    F.round(F.sqrt(F.avg(F.pow(F.col("error"), 2))), 4).alias("rmse"),
    F.round(F.avg("error"), 4).alias("bias_prediction_minus_actual"),
    F.round(F.sum(F.abs("error") * F.col("trip_weight")) / F.sum("trip_weight"), 4).alias("weighted_mae"),
]
by_horizon = persisted.groupBy("target", "horizon").agg(*aggregations).orderBy("target", "horizon")
by_target = persisted.groupBy("target").agg(*aggregations).orderBy("target")
display(by_horizon)
dbutils.notebook.exit(json.dumps({
    "table": output,
    "rows": len(actual_rows),
    "horizon_groups": by_horizon.count(),
    "by_target": [row.asDict() for row in by_target.collect()],
}))
