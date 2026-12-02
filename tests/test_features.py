from datetime import datetime

import pandas as pd

from gridcast import features


def quarter_hours(start: str, values: list[float]) -> pd.Series:
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="15min"))


def test_hourly_sums_quarters_into_mwh():
    readings = quarter_hours("2026-01-01 00:00", [1000.0] * 8)
    result = features.hourly(readings)
    assert result.tolist() == [4.0, 4.0]
    assert result.index[1] == pd.Timestamp("2026-01-01 01:00")


def test_hourly_drops_duplicates_glitches_and_incomplete_hours():
    readings = quarter_hours("2026-01-01 00:00", [1000.0] * 12)
    readings = pd.concat([readings, readings.iloc[:2]])  # duplicated timestamps
    readings.iloc[5] = 0.0  # glitch inside the second hour
    readings = readings.drop(readings.index[9])  # the third hour loses a reading

    assert features.hourly(readings).index.tolist() == [pd.Timestamp("2026-01-01 00:00")]


def test_build_only_uses_data_at_least_three_days_old():
    hours = pd.date_range("2026-01-01", periods=24 * 20, freq="h")
    consumption = pd.Series(range(len(hours)), index=hours, dtype=float)
    df = features.build(consumption, pd.Series(dtype=float), until=datetime(2026, 1, 22, 23))

    row = df.loc["2026-01-15 10:00"]
    assert row["lag_3d"] == consumption[pd.Timestamp("2026-01-12 10:00")]
    assert row["lag_7d"] == consumption[pd.Timestamp("2026-01-08 10:00")]
    assert row["mean_7d"] < consumption[pd.Timestamp("2026-01-12 10:00")]  # ends 3 days before

    tomorrow = df.loc["2026-01-22"]
    assert tomorrow["mwh"].isna().all()
    assert tomorrow["lag_3d"].notna().all()


def test_build_flags_portuguese_holidays():
    hours = pd.date_range("2026-12-20", periods=24 * 10, freq="h")
    df = features.build(pd.Series(1.0, index=hours), pd.Series(dtype=float), until=hours[-1])
    assert df.loc["2026-12-25", "holiday"].eq(1).all()
    assert df.loc["2026-12-23", "holiday"].eq(0).all()
