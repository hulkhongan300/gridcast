"""Daily update: fetch new data, retrain, forecast tomorrow and store everything.

Run with ``python -m gridcast.pipeline``. Set ``OLLAMA_URL`` to also write a plain-language summary.
"""

import logging
import os
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import Engine

from gridcast import db, explain, features, model, sources

log = logging.getLogger(__name__)

HISTORY_START = date(2023, 1, 1)  # first day of E-REDES' national consumption data
REFETCH_DAYS = 3  # E-REDES revises its latest values, so fetch a few known days again


def update(engine: Engine, client: httpx.Client, today: date, ollama_url: str | None = None) -> dict:
    db.init(engine)

    last = db.last_hour(engine, "consumption")
    since = last.date() - timedelta(days=REFETCH_DAYS) if last else HISTORY_START
    db.save_consumption(engine, features.hourly(sources.eredes(client, sources.CONSUMPTION, since)))
    db.save_forecast(engine, "eredes", features.hourly(sources.eredes(client, sources.OFFICIAL_FORECAST, since)))

    last_temp = db.last_hour(engine, "temperature")
    # Overlap with stored values: the newest ones came from the forecast model and get replaced by reanalysis.
    temp_since = last_temp.date() - timedelta(days=10) if last_temp else HISTORY_START
    db.save_temperature(engine, sources.temperatures(client, temp_since))

    tomorrow = today + timedelta(days=1)
    df = features.build(
        db.load(engine, "consumption", "mwh"),
        db.load(engine, "temperature", "celsius"),
        until=datetime.combine(tomorrow, time(23)),
    )
    db.save_forecast(engine, "backtest", model.backtest(df))

    forecast = model.predict(model.fit(df), df.loc[str(tomorrow)])
    # Keep the first forecast made for each hour: that is the honest day-ahead one.
    db.save_forecast(engine, "model", forecast, overwrite=False)

    if ollama_url and not db.has_summary(engine, tomorrow):
        stored = db.load(engine, "forecasts where source = 'model'", "mwh")[str(tomorrow)]  # the first forecast
        lines = explain.facts(stored, df["mwh"].dropna(), df["temp"].dropna())
        if text := explain.summarize(client, ollama_url, lines):
            db.save_summary(engine, tomorrow, text, explain.MODEL)

    summary = {"date": tomorrow.isoformat(), "total_mwh": round(float(forecast.sum())),
               "latest_data": str(db.last_hour(engine, "consumption")), "summary": db.has_summary(engine, tomorrow)}
    log.info("Forecast stored: %s", summary)
    return summary


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    today = datetime.now(ZoneInfo("Europe/Lisbon")).date()
    with httpx.Client(follow_redirects=True) as client:
        update(db.engine_from_env(), client, today, os.environ.get("OLLAMA_URL"))


if __name__ == "__main__":
    main()
