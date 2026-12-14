# Forecasting Uber and Lyft Ride Counts in NYC and Estimating the Impact of Subway Disruptions

**Farhod Ibragimov** · MS in Data Science Capstone, CUNY School of Professional Studies

**Capstone course instructor** · Professor George Hagstrom

I started this project with a question. How much can I tell about ride pickups in New York City before the next hour begins? I wanted to see how far past pickup counts could get me, and when weather, events, or location might help. I also wanted to look at a related question. What happens to pickups near a subway disruption when trains actually stop serving a station?

I originally called what I was forecasting ride demand. I hadn't accounted for someone who sees a high fare or a longer wait than they expected and decides against taking the ride. A completed-trip record can't tell me how many people made that choice. I call my target **completed pickups** because that's what I can count.

This is my CUNY SPS MS in Data Science capstone project. I built an hourly forecasting pipeline for NYC taxi zones and a separate causal analysis of measured subway service loss. The website shows live and previous forecasts, a historical replay, a driver view for comparing expected pickups across zones, and the subway research.

## What I found

- **Pickup forecasting.** In the September 2026 replay, XGBoost with Tweedie loss and weekly MSTL reduced MAE from **19.03 to 14.11 pickups** against repeating last week. In a separate September backtest, the live-input model used prior-year seasonality and omitted recent pickup counts. Its MAE was **15.56 pickups**.
- **Wait and fare.** In the September live-input backtest, trip-weighted MAE was **42 seconds** for the hourly median pickup wait, **$0.49 per mile**, and **$0.090 per minute** for the hourly base fare rates.
- **Subway disruptions and ride pickups.** With comparison zones drawn from across NYC, the estimated change was **17.01 additional completed pickups per affected zone-hour** during qualifying service loss (95% confidence interval **11.30 to 22.72**, **412 incident–zone pairs from 170 incidents**). The original same-borough analysis estimated **18.06**.

## Explore the project

- **Live forecast.** Choose a neighborhood and forecast issue to see six hours of expected pickups, median rider wait, and base fare per mile and minute across 262 NYC taxi zones. Hover or tap the chart to see hourly counts. The weather and events view shows forecast conditions, venue listings, and published or estimated event end times. [Open Live Forecast](https://farhodibr.github.io/nyc-mobility-digital-twin/forecast.html#live-forecast)
- **What if?** Compare the pickup forecast under dry, rainy, warmer, cooler, or windy conditions. The same map compares forecasts with and without a hypothetical Yankees or Mets home game in the stadium’s taxi zone. Databricks scores the scenarios with the hourly forecast, so the map can respond immediately. [Open the dashboard and select What if?](https://farhodibr.github.io/nyc-mobility-digital-twin/forecast.html#live-forecast)
- **Driver view.** Use GPS or choose a taxi zone to see pickup forecasts, weather, and events. Compare nearby zones or rank the busiest zones citywide for an upcoming hour, then open directions in Google Maps or Waze. [Open the driver page](https://farhodibr.github.io/nyc-mobility-digital-twin/driver.html)
- **Historical replay.** Advance the September replay clock to reveal recorded pickups and compare them with the forecast. [Open Historical Replay](https://farhodibr.github.io/nyc-mobility-digital-twin/forecast.html#historical-replay)
- **Subway research.** Explore the estimated pickup changes around measured service disruptions and inspect matched incidents. [Open the subway research and incident explorer](https://farhodibr.github.io/nyc-mobility-digital-twin/subway-research.html)

The site opens in light mode and remembers your dark mode choice.

### Ask the capstone assistant

The website includes an AI assistant for this capstone. Use it to look up pickups, median wait, and base fare rates for a taxi zone and hour in the selected live forecast issue. It can chart all six hours or compare zones. The project guide takes questions about the data pipeline, model experiments, historical replay, and subway research. It can also look up matched subway incidents. The assistant is intended for capstone questions.

The live dashboard also supports questions about the covered concerts and home games listed in the selected forecast issue and sends broader methodology questions to the project assistant.

- [Open the project guide and assistant](https://farhodibr.github.io/nyc-mobility-digital-twin/assistant.html)

To serve the local replay files, run the following from the project folder and open [localhost:8000](http://localhost:8000).

```sh
python -m http.server 8000 --directory website/dist
```

## Follow the notebooks

- **Forecasting.** I start by [building the zone-hour data](notebooks/data_engineering1_organized_v3.ipynb), then [check which weather forecasts were available](notebooks/03_archived_weather_forecast_production_updated.ipynb) under my timing rule. The [data exploration](notebooks/03b_production_dataset_eda.ipynb) leads into the [model comparison](notebooks/04_production_modeling_refactored_v2.ipynb). I use a [separate experiment](notebooks/05_borough_feature_experiment_with_ensemble.ipynb) to see what borough information and an ensemble add.
- **Subway disruptions.** I first [measure service loss](notebooks/03_mta_disruptions_measured_v3_1.ipynb) and [check examples by hand](notebooks/04_mta_disruptions_validation.ipynb). Then I [compare pickup counts](notebooks/08_subway_fhv_causal_analysis_storytelling.ipynb) around disruptions and look at how the results change under different matching choices.

The later experiments cover [weekly MSTL and Tweedie loss](notebooks/11_mstl_pickup_forecast_experiment.ipynb), [pickup forecasts without recent TLC counts](notebooks/12_tweedie_pickup_lag_ablation.ipynb), and [wait and fare forecasts with live inputs](notebooks/13_live_wait_fare_backtest.ipynb). The [citywide matching notebook](notebooks/08_subway_fhv_causal_analysis_citywide.ipynb) supplies the results shown on the subway research page.

I explored airport arrivals as a possible input for pickup forecasts. I could work with historical flight records, but I did not find a free source that reliably provided scheduled arrivals before each forecast was issued. I left airport arrivals out of the forecasting models.

The [Databricks runner](databricks/run_live_forecast.py) collects inputs, scores the four forecast targets, and saves each issue. The [website publisher](databricks/publish_website_forecast.py) publishes the forecast feed, and the [monthly archive script](databricks/publish_monthly_forecasts.py) packages earlier issues.

The [project report](reports/NYC_Mobility_Digital_Twin_Final_Report.docx) has the full write-up, and the [subway research guide](reports/NYC_subway_FHV_research_guide.pdf) walks through the disruption analysis step by step.

I also put together a [pickup wait baseline](notebooks/09_wait_time_baseline.ipynb) to see how far a zone’s usual wait for that weekday and hour can get me. The [wait and fare forecast](notebooks/10_wait_and_fare_forecast.ipynb) builds on it with the same forecast rows as the pickup model, and its July forecasts appear in the replay under each zone.

To rebuild the wait and fare forecasts, build the hourly table from the TLC trip files, run notebook 10, then export and check the replay files:

```sh
python scripts/build_zone_hour_wait_price.py --bronze-dir data/bronze
python website/export_wait_price.py
node website/check-wait-price.cjs
```

## Run the analysis locally

The download script fetches the prepared data and saved model from a fixed Hugging Face revision, about 670 MiB. You can download it without an account. [View the data snapshot](https://huggingface.co/datasets/glavvrach79/nyc-mobility-digital-twin/tree/5bf35b8304f2c43f34946ca070ac3f642c8bf80d)

```sh
conda env create -f environment.yml
conda activate ride-demand
python -m pip install -e . huggingface_hub
python tools/download_data.py
python -m pytest
jupyter lab
```

The prepared snapshot is the starting point for the original forecasting, causal analysis, and July replay. Later retraining and live-input experiments also need refreshed monthly feature tables, saved model artifacts, and seasonal profiles. The hosted dashboard and checked-in replay files can be explored without those training inputs. Rebuilding everything from scratch also takes the original TLC records, archived transit and weather inputs, and credentials for some data collection steps.

## What I checked from a clean copy

I downloaded the public snapshot without signing in and regenerated all 1,160,136 July forecasts with the saved model. I also ran the archived-weather validation and subway validation notebooks. The subway notebook can show the saved labels and summaries from the snapshot. To inspect the underlying train stops for an example, you’ll need the daily reduced train files.

The forecasting EDA and causal analysis notebooks also ran end to end. On Windows, I needed the Conda environment active before launching Jupyter so the plotting libraries could load. The causal notebook’s optional same-zone XGBoost comparison uses a CUDA-capable GPU and takes longer than the main analysis. Set `RUN_XGBOOST_APPENDIX = False` to run just the main analysis and its robustness checks.

I ran the production modeling notebook end to end on a CUDA-capable Windows machine, including the XGBoost, CatBoost, and LightGBM comparisons, feature experiments, and final evaluation. Full training takes substantially longer than running the replay with the saved model.

The borough experiment also ran end to end, including both XGBoost feature configurations, LightGBM training, and the ensemble comparison.

The data engineering and subway measurement notebooks document how I built the inputs. They need source files outside the prepared snapshot.
