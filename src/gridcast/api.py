"""REST API and the demo page. It only reads the database; the pipeline writes it."""

from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import Engine, text

from gridcast import db


class HourValue(BaseModel):
    hour: datetime
    mwh: float


class Forecast(BaseModel):
    date: date
    total_mwh: float
    peak: HourValue
    hours: list[HourValue]
    created_at: datetime
    summary: str | None
    summary_model: str | None


class HistoryPoint(BaseModel):
    hour: datetime
    actual: float | None
    model: float | None
    backtest: float | None
    eredes: float | None
    naive: float | None
    temperature: float | None


class Accuracy(BaseModel):
    days: int
    gridcast: float | None
    eredes: float | None
    naive: float | None


HISTORY_SQL = text("""
    select h.hour, c.mwh as actual, m.mwh as model, b.mwh as backtest, e.mwh as eredes,
           w.mwh as naive, t.celsius as temperature
    from generate_series(cast(:start as timestamp), cast(:end as timestamp), interval '1 hour') as h(hour)
    left join consumption c on c.hour = h.hour
    left join forecasts m on m.source = 'model' and m.hour = h.hour
    left join forecasts b on b.source = 'backtest' and b.hour = h.hour
    left join forecasts e on e.source = 'eredes' and e.hour = h.hour
    left join consumption w on w.hour = h.hour - interval '7 days'
    left join temperature t on t.hour = h.hour
    order by h.hour
""")

# Daily MAPE over the same whole days for every method, so the numbers are comparable.
# gridcast is the live forecast when there is one, otherwise the out-of-sample backtest.
ACCURACY_SQL = text("""
    with daily as (
        select date_trunc('day', c.hour) as day,
               count(*) as hours,
               sum(c.mwh) as actual,
               sum(coalesce(m.mwh, b.mwh)) as gridcast, count(coalesce(m.mwh, b.mwh)) as gridcast_hours,
               sum(e.mwh) as eredes, count(e.mwh) as eredes_hours,
               sum(w.mwh) as naive, count(w.mwh) as naive_hours
        from consumption c
        left join forecasts m on m.source = 'model' and m.hour = c.hour
        left join forecasts b on b.source = 'backtest' and b.hour = c.hour
        left join forecasts e on e.source = 'eredes' and e.hour = c.hour
        left join consumption w on w.hour = c.hour - interval '7 days'
        where c.hour > (select max(hour) from consumption) - make_interval(days => :days)
        group by 1
    )
    select count(*) as days,
           avg(abs(gridcast - actual) / actual) as gridcast,
           avg(abs(eredes - actual) / actual) as eredes,
           avg(abs(naive - actual) / actual) as naive
    from daily
    where hours = 24 and gridcast_hours = 24 and eredes_hours = 24 and naive_hours = 24
""")


def create_app(engine: Engine) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.init(engine)
        yield

    app = FastAPI(
        title="gridcast",
        description="Day-ahead forecast of Portugal's electricity consumption, compared with the official one.",
        version="0.1.0",
        lifespan=lifespan,
    )

    @app.get("/api/forecast", response_model=Forecast, summary="Latest day-ahead forecast, hour by hour")
    def forecast():
        with engine.connect() as conn:
            rows = conn.execute(text("""
                select hour, mwh, created_at from forecasts
                where source = 'model'
                  and hour >= (select date_trunc('day', max(hour)) from forecasts where source = 'model')
                order by hour
            """)).all()
            if not rows:
                raise HTTPException(404, "No forecast yet: run `python -m gridcast.pipeline` first")
            summary = conn.execute(text("select text, model from summaries where day = :day"),
                                   {"day": rows[0].hour.date()}).one_or_none()
        hours = [HourValue(hour=r.hour, mwh=r.mwh) for r in rows]
        return Forecast(
            date=rows[0].hour.date(),
            total_mwh=sum(h.mwh for h in hours),
            peak=max(hours, key=lambda h: h.mwh),
            hours=hours,
            created_at=rows[0].created_at,
            summary=summary.text if summary else None,
            summary_model=summary.model if summary else None,
        )

    @app.get("/api/history", response_model=list[HistoryPoint], summary="Actual vs forecasts, hour by hour")
    def history(days: int = Query(14, ge=1, le=90, description="Days before tomorrow to include")):
        with engine.connect() as conn:
            end = conn.execute(text("select max(hour) from forecasts where source = 'model'")).scalar()
            end = end or conn.execute(text("select max(hour) from consumption")).scalar()
            if end is None:
                return []
            start = end.replace(hour=0) - timedelta(days=days)
            return [HistoryPoint(**r._mapping) for r in conn.execute(HISTORY_SQL, {"start": start, "end": end})]

    @app.get("/api/accuracy", response_model=Accuracy, summary="Daily mean absolute percentage error by method")
    def accuracy(days: int = Query(90, ge=7, le=365, description="Window of days with actual data")):
        with engine.connect() as conn:
            return Accuracy(**conn.execute(ACCURACY_SQL, {"days": days}).one()._mapping)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    app.mount("/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="static")
    return app


app = create_app(db.engine_from_env())
