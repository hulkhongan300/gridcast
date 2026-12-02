"""Turns raw readings into an hourly table of features for the model."""

from datetime import datetime

import holidays
import pandas as pd

# E-REDES publishes about two days late, so a forecast for tomorrow can only use data at least 3 days old.
LAG_HOURS = 72
FEATURES = ["hour", "weekday", "day_of_year", "holiday", "temp", "lag_3d", "lag_7d", "mean_7d"]


def hourly(quarter_hours: pd.Series) -> pd.Series:
    """Sums 15-minute kWh into hourly MWh, dropping duplicates, glitches and incomplete hours."""
    readings = quarter_hours[~quarter_hours.index.duplicated()]
    # The feed has occasional zeros and partial readings far below any real national load.
    readings = readings[readings > 0.3 * readings.median()]
    groups = readings.groupby(readings.index.floor("h"))
    complete = groups.count() == 4
    return (groups.sum()[complete] / 1000).rename("mwh")


def build(consumption: pd.Series, temperature: pd.Series, until: datetime) -> pd.DataFrame:
    """One row per hour from the first reading to ``until``; ``mwh`` is the target (NaN when unknown)."""
    index = pd.date_range(consumption.index.min(), until, freq="h", name="hour")
    df = pd.DataFrame(index=index)
    df["mwh"] = consumption.reindex(index)
    df["temp"] = temperature.reindex(index)
    df["hour"] = index.hour
    df["weekday"] = index.day_of_week
    df["day_of_year"] = index.day_of_year
    national = holidays.Portugal(years=range(index.min().year, index.max().year + 1))
    df["holiday"] = index.normalize().isin(pd.to_datetime(list(national))).astype(int)
    df["lag_3d"] = df["mwh"].shift(LAG_HOURS)
    df["lag_7d"] = df["mwh"].shift(7 * 24)
    df["mean_7d"] = df["mwh"].shift(LAG_HOURS).rolling(7 * 24, min_periods=5 * 24).mean()
    return df
