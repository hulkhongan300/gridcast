# gridcast

[![CI](https://github.com/hulkhongan300/gridcast/actions/workflows/ci.yml/badge.svg)](https://github.com/hulkhongan300/gridcast/actions/workflows/ci.yml)

Day-ahead forecast of Portugal's electricity consumption, hour by hour, built on open data and compared with the official forecast from E-REDES, the national distribution network operator.

## Results

Daily error over the last 85 full days with data (September–November 2026), measured on the same days for every method:

| Method | Mean absolute percentage error |
|---|---|
| **gridcast** (gradient boosting, weather and calendar) | **2.5%** |
| Naive: same hour last week | 3.5% |
| E-REDES official forecast | 4.1% |

The E-REDES forecast is a long-range forecast published for the whole year, so it is a reference rather than a like-for-like rival. The naive method is the usual baseline any model has to beat.

## Screenshots

_Coming soon._

## Live demo

_Coming soon._

## How it works

1. **Data:**
   - [E-REDES Open Data](https://e-redes.opendatasoft.com): national consumption every 15 minutes since 2023, plus the official forecast;
   - [Open-Meteo](https://open-meteo.com): hourly temperature in Lisbon and Porto, both observed and forecast.
2. **Cleaning:** removes duplicate timestamps and glitches (zeros or partial readings) and keeps only complete hours. E-REDES labels local times with a `+00:00` suffix, so timestamps are treated as Portugal local time.
3. **Features:**
   - calendar: hour, weekday, day of year and Portuguese public holidays;
   - temperature;
   - consumption 3 and 7 days earlier, and the 7-day average ending 3 days earlier.

   E-REDES publishes data about two days late, so a forecast for tomorrow can only use values that are at least 3 days old.
4. **Model:** scikit-learn `HistGradientBoostingRegressor`, retrained every day on the full history (a few seconds).
5. **Evaluation:**
   - **Backtest:** each run retrains on everything before the last 90 days and predicts those days. Observed temperatures stand in for forecast ones, so this is slightly optimistic.
   - **Live forecasts:** each forecast is stored the day before and never overwritten, so live accuracy builds up honestly over time.
   - **Accuracy:** MAPE of daily totals, computed in SQL.

## Architecture

```
E-REDES + Open-Meteo ──▶ pipeline (daily) ──▶ PostgreSQL ──▶ FastAPI ──▶ REST API, /docs, demo page
                         fetch, train, forecast
```

```
src/gridcast/
├── sources.py    downloads from E-REDES and Open-Meteo (httpx)
├── features.py   cleaning and feature engineering (pandas)
├── model.py      training, backtest and forecast (scikit-learn)
├── db.py         PostgreSQL access (SQLAlchemy Core) and schema.sql
├── pipeline.py   daily job: fetch → train → forecast → store
├── api.py        REST API (FastAPI) and the SQL behind it
└── static/       demo page (Chart.js)
```

The pipeline writes to the database and the API only reads from it, so a slow or failed update never takes the site down.

## API

Interactive docs at `/docs` (OpenAPI).

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/forecast` | Latest day-ahead forecast: 24 hours, total and peak |
| `GET` | `/api/history?days=14` | Actual, live forecast, backtest, official forecast, naive and temperature per hour |
| `GET` | `/api/accuracy?days=90` | Daily MAPE of each method over the same days |
| `GET` | `/health` | Liveness check |

## Running locally

Requirements: Docker. For development without Docker you also need Python 3.13 or newer.

```bash
docker compose up -d --build                           # PostgreSQL on :5433, API on :8000
docker compose run --rm api python -m gridcast.pipeline # fetch data and forecast (about 20 s the first time)
```

Open http://localhost:8000. Run the pipeline once a day (for example with cron) to keep the forecasts going.

Development setup:

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
docker compose up -d db
python -m gridcast.pipeline
uvicorn gridcast.api:app --reload
```

`DATABASE_URL` defaults to `postgresql+psycopg://gridcast:gridcast@localhost:5433/gridcast`.

## Tests

```bash
ruff check .
pytest        # needs Docker: integration tests run against PostgreSQL in Testcontainers
```

- **No network:** the tests replace E-REDES and Open-Meteo with a fake transport that serves synthetic data.
- **Unit tests:** cleaning, no look-ahead in the features, holidays, and parsing the source formats.
- **Integration tests:** the whole daily pipeline (first run, re-run, next day) and every API endpoint.
- **CI:** GitHub Actions runs lint, tests and the Docker build on every push and pull request.
