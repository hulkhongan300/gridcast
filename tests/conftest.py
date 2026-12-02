"""Shared fixtures: a real PostgreSQL (Testcontainers) and a fake network with synthetic data."""

import json
from datetime import date, datetime, timedelta

import httpx
import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine
from testcontainers.community.postgres import PostgresContainer

from gridcast import sources

TODAY = date(2026, 6, 15)
START = datetime(2026, 1, 1)
OLLAMA_URL = "http://ollama.test"
LATEST_DATA = datetime.combine(TODAY - timedelta(days=2), datetime.min.time())  # published two days late


def synthetic_temperature(index: pd.DatetimeIndex) -> pd.Series:
    seasonal = 15 - 6 * np.cos(2 * np.pi * index.day_of_year / 365)
    daily = 4 * np.sin(2 * np.pi * (index.hour - 9) / 24)
    return pd.Series(seasonal + daily, index=index)


def synthetic_consumption(index: pd.DatetimeIndex) -> pd.Series:
    """Hourly MWh with a daily shape, quieter weekends and more heating when it is cold."""
    rng = np.random.default_rng(42)
    daily = 1 + 0.25 * np.sin(2 * np.pi * (index.hour - 6) / 24)
    weekend = np.where(index.day_of_week >= 5, 0.85, 1.0)
    heating = 1 + 0.02 * np.clip(16 - synthetic_temperature(index).to_numpy(), 0, None)
    return pd.Series(5000 * daily * weekend * heating * rng.normal(1, 0.01, len(index)), index=index)


def eredes_csv(mwh: pd.Series, since: date) -> str:
    quarters = mwh.resample("15min").ffill().reindex(pd.date_range(mwh.index[0], mwh.index[-1] + pd.Timedelta("45min"),
                                                                 freq="15min")).ffill()
    quarters = quarters[quarters.index >= pd.Timestamp(since)]
    lines = [f"{t:%Y-%m-%dT%H:%M:%S}+00:00,{v * 1000 / 4}" for t, v in quarters.items()]
    return "﻿datahora,total\n" + "\n".join(lines) + "\n"


def open_meteo_json(start: date, end: date) -> str:
    index = pd.date_range(start, datetime.combine(end, datetime.min.time()) + timedelta(hours=23), freq="h")
    temps = synthetic_temperature(index)
    place = {"hourly": {"time": [f"{t:%Y-%m-%dT%H:%M}" for t in index], "temperature_2m": temps.round(1).tolist()}}
    return json.dumps([place, place])


def fake_network(latest_data: datetime = LATEST_DATA, today: date = TODAY, ollama_fails: bool = False) -> httpx.Client:
    actual = synthetic_consumption(pd.date_range(START, latest_data + timedelta(hours=23), freq="h"))
    official = synthetic_consumption(pd.date_range(START, datetime(2026, 12, 31, 23), freq="h")) * 1.03

    def handle(request: httpx.Request) -> httpx.Response:
        url, params = str(request.url), request.url.params
        if sources.EREDES_URL in url:
            since = date.fromisoformat(params["where"].split("'")[1])
            series = actual if sources.CONSUMPTION in url else official
            return httpx.Response(200, text=eredes_csv(series, since))
        if url.startswith(sources.FORECAST_URL):
            return httpx.Response(200, text=open_meteo_json(today - timedelta(days=7), today + timedelta(days=2)))
        if url.startswith(sources.ARCHIVE_URL):
            return httpx.Response(200, text=open_meteo_json(date.fromisoformat(params["start_date"]),
                                                            date.fromisoformat(params["end_date"])))
        if url.startswith(OLLAMA_URL):
            if ollama_fails:
                return httpx.Response(500, json={"error": "model runner crashed"})
            if request.url.path == "/api/pull":
                return httpx.Response(200, json={"status": "success"})
            facts = json.loads(request.content)["prompt"].split("\n- ", 1)[1]
            return httpx.Response(200, json={"response": " ".join(facts.split("\n- "))})  # a model that only rephrases
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(handle))


@pytest.fixture(scope="session")
def postgres():
    with PostgresContainer("postgres:17-alpine", driver="psycopg") as container:
        yield container


@pytest.fixture
def engine(postgres):
    """A clean database for each test."""
    engine = create_engine(postgres.get_connection_url())
    with engine.begin() as conn:
        conn.exec_driver_sql("drop table if exists consumption, temperature, forecasts, summaries")
    yield engine
    engine.dispose()
