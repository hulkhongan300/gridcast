from datetime import date

import pandas as pd

from gridcast import sources
from tests.conftest import fake_network


def test_eredes_reads_local_time_and_skips_the_bom():
    with fake_network() as client:
        series = sources.eredes(client, sources.CONSUMPTION, date(2026, 3, 1))

    assert series.index.min() == pd.Timestamp("2026-03-01 00:00")
    assert series.index.tz is None
    assert series.index.to_series().diff().dropna().eq(pd.Timedelta("15min")).all()


def test_temperatures_join_archive_and_forecast():
    with fake_network() as client:
        temps = sources.temperatures(client, date(2026, 5, 1))

    assert temps.index.min() == pd.Timestamp("2026-05-01 00:00")
    assert temps.index.max() == pd.Timestamp("2026-06-17 23:00")  # forecast reaches the day after tomorrow
    assert temps.index.is_unique
