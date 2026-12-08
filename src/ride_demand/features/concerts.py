"""Attach the trained concert-night flags to live zone-hour forecast rows."""

from datetime import timedelta

import pandas as pd

LOCAL_TIMEZONE = "America/New_York"


def add_concert_windows(
    forecasts: pd.DataFrame, mapped_events: pd.DataFrame,
) -> pd.DataFrame:
    """Flag the 22:00, 23:00 and next-day 00:00 target hours.

    Events retain their original start and optional end timestamps in the
    input snapshot. Only the New York start date and zone drive the flags.
    """
    event_start = pd.to_datetime(mapped_events["start_at_utc"], utc=True)
    target = pd.to_datetime(forecasts["target_hour_utc"], utc=True)
    if event_start.isna().any() or target.isna().any():
        raise ValueError("Concert starts and forecast target hours must be present")

    event_dates = event_start.dt.tz_convert(LOCAL_TIMEZONE).dt.date
    concert_days = pd.MultiIndex.from_arrays(
        [mapped_events["location_id"], event_dates],
    ).unique()
    local_target = target.dt.tz_convert(LOCAL_TIMEZONE)
    target_dates = local_target.dt.date
    same_day = pd.MultiIndex.from_arrays([forecasts["location_id"], target_dates])
    previous_day = pd.MultiIndex.from_arrays(
        [forecasts["location_id"], target_dates.map(lambda day: day - timedelta(days=1))],
    )
    core = same_day.isin(concert_days) & local_target.dt.hour.isin([22, 23]).to_numpy()
    midnight = previous_day.isin(concert_days) & local_target.dt.hour.eq(0).to_numpy()
    return forecasts.assign(is_concert_window=core, is_wide_concert_window=core | midnight)
