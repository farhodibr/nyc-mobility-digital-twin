# Live forecasting on Databricks

The live job builds one issue for 262 NYC taxi zones and six forecast horizons. Each row contains forecasts for completed pickups, median pickup wait, base fare per mile, and base fare per minute.

## Job tasks

1. Run [`run_live_forecast.py`](run_live_forecast.py). It fetches weather and event inputs, archives the event snapshots, adds calendar and prior-year seasonal features, and calls [`score_live_forecast.py`](score_live_forecast.py). It saves the feature and forecast Parquet files, the issue manifest, and the JSON website feed.
2. Run [`publish_website_forecast.py`](publish_website_forecast.py) after scoring succeeds. Map its `website_feed` parameter to the scoring task’s `website_feed` output, for example `{{tasks.score.taskValues.website_feed}}` when the scoring task is named `score`. The publisher writes `latest.json` to the `live-feed` branch.
3. Schedule [`publish_monthly_forecasts.py`](publish_monthly_forecasts.py) separately if you want to archive forecast batches on Hugging Face. It defaults to dry-run mode. Use an explicit month for a backfill.

The website deployment scripts manage the GitHub Pages files. The subway alert archiver collects inputs for the causal study and runs independently of forecast scoring.

## Workspace setup

- Put the runner, scorer, weather and sports collectors, [concert collector](../scripts/fetch_live_concerts.py), and [concert feature module](../src/ride_demand/features/concerts.py) on the Databricks Python import path. The deployed files use a workspace folder for these modules. Set the workspace path in the entry points to the folder in your deployment.
- Set the Unity Catalog volume paths to your artifact location. The scoring bundle needs its model manifest and four model files, the weather request-class mapping, taxi-zone geometry, and prior-year MSTL profiles. Keep the model checksums and feature lists from the manifest with the model files.
- Provide the `nyc-mobility-forecast` secret scope with `ticketmaster-api-key` for scoring, `github-pages-write-token` for the forecast publisher, and `huggingface-write-token` if you enable the monthly archive. Use repository and dataset permissions appropriate for each publishing task.
- Set the GitHub and Hugging Face destinations in the publishers for your deployment. The existing capstone website reads the forecast feed from the capstone’s GitHub repository.

## Verification

Run the scorer with `verify_only=true` and the bundle’s parity feature and prediction files to compare model outputs before connecting the publishing task. After an end-to-end issue, check for 1,572 unique zone–horizon rows, all four outputs per row, and an issuance timestamp before the first target hour. Verify that the website displays the same issue timestamp.
