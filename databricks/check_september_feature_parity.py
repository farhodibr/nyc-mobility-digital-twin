# Databricks notebook source
"""Rebuild and audit the archived September production features on Databricks."""

# COMMAND ----------

# MAGIC %pip install pandas==2.3.3 duckdb holidays xgboost

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import base64
import io
import runpy
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


dbutils.widgets.text("bundle_dir", "")
bundle_dir = Path(dbutils.widgets.get("bundle_dir"))
parts = sorted(bundle_dir.glob("september_parity_part_*.txt"))
if len(parts) != 4:
    raise ValueError(f"Expected four parity bundle parts, found {len(parts)}")

with TemporaryDirectory() as scratch:
    root = Path(scratch)
    with ZipFile(io.BytesIO(b"".join(base64.b64decode(path.read_bytes(), validate=True) for path in parts))) as archive:
        archive.extractall(root)
    output = io.StringIO()
    with redirect_stdout(output):
        runpy.run_path(str(root / "check_parity.py"), run_name="__main__")
    result = output.getvalue().strip()

print(result)
dbutils.notebook.exit(result.splitlines()[-1])
