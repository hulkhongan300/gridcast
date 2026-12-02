from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from gridcast import db, pipeline
from gridcast.api import create_app
from tests.conftest import OLLAMA_URL, TODAY, fake_network


@pytest.fixture
def updated(engine):
    with fake_network() as client:
        summary = pipeline.update(engine, client, TODAY)
    return engine, summary


def test_pipeline_forecasts_every_hour_of_tomorrow(updated):
    engine, summary = updated
    assert summary["date"] == "2026-06-16"
    model = db.load(engine, "forecasts where source = 'model'", "mwh")
    assert len(model) == 24
    assert model.index.min().date() == TODAY + timedelta(days=1)


def test_rerunning_keeps_the_first_forecast(updated):
    engine, _ = updated
    first = db.load(engine, "forecasts where source = 'model'", "mwh")
    with fake_network() as client:
        pipeline.update(engine, client, TODAY)
    assert db.load(engine, "forecasts where source = 'model'", "mwh").equals(first)


def test_next_day_fetches_incrementally(updated):
    engine, _ = updated
    with fake_network(today=TODAY + timedelta(days=1)) as client:
        pipeline.update(engine, client, TODAY + timedelta(days=1))
    model = db.load(engine, "forecasts where source = 'model'", "mwh")
    assert model.index.max().date() == date(2026, 6, 17)
    assert len(model) == 48


def test_api_serves_forecast_history_and_accuracy(updated):
    engine, _ = updated
    with TestClient(create_app(engine)) as api:
        forecast = api.get("/api/forecast").json()
        assert forecast["date"] == "2026-06-16"
        assert len(forecast["hours"]) == 24
        assert forecast["peak"]["mwh"] == max(h["mwh"] for h in forecast["hours"])

        history = api.get("/api/history?days=7").json()
        assert len(history) == 8 * 24
        assert history[-1]["model"] is not None and history[-1]["actual"] is None
        assert history[0]["actual"] is not None and history[0]["backtest"] is not None

        accuracy = api.get("/api/accuracy").json()
        assert accuracy["days"] > 60
        # The fake official forecast is the actual curve scaled by 1.03 (plus noise), so its error is ~3%.
        assert accuracy["eredes"] == pytest.approx(0.03, abs=0.005)
        assert 0 < accuracy["gridcast"] < 0.05 and 0 < accuracy["naive"] < 0.05

        assert api.get("/api/history?days=0").status_code == 422
        assert api.get("/").status_code == 200


def test_api_without_data_says_how_to_get_it(engine):
    with TestClient(create_app(engine)) as api:
        response = api.get("/api/forecast")
        assert response.status_code == 404
        assert "pipeline" in response.json()["detail"]
        assert api.get("/api/history").json() == []


def test_pipeline_stores_a_summary_from_the_local_model(engine):
    with fake_network() as client:
        summary = pipeline.update(engine, client, TODAY, OLLAMA_URL)
    assert summary["summary"] is True
    with TestClient(create_app(engine)) as api:
        forecast = api.get("/api/forecast").json()
    assert forecast["summary"].startswith("Tomorrow is Tuesday 16 June")
    assert forecast["summary_model"] == "qwen3:0.6b"


def test_pipeline_still_forecasts_when_the_model_is_down(engine):
    with fake_network(ollama_fails=True) as client:
        summary = pipeline.update(engine, client, TODAY, OLLAMA_URL)
    assert summary["summary"] is False
    with TestClient(create_app(engine)) as api:
        forecast = api.get("/api/forecast").json()
    assert len(forecast["hours"]) == 24 and forecast["summary"] is None
