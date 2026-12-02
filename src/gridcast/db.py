"""PostgreSQL access with SQLAlchemy Core."""

import os
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, create_engine, text

DEFAULT_URL = "postgresql+psycopg://gridcast:gridcast@localhost:5433/gridcast"


def engine_from_env() -> Engine:
    url = os.environ.get("DATABASE_URL", DEFAULT_URL)
    # Hosting providers hand out plain postgres:// URLs; SQLAlchemy needs to be told to use psycopg 3.
    url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)
    return create_engine(url, pool_pre_ping=True)


def init(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.exec_driver_sql((Path(__file__).parent / "schema.sql").read_text())


def save_consumption(engine: Engine, mwh: pd.Series) -> None:
    _upsert(engine, "insert into consumption (hour, mwh) values (:hour, :value) "
                    "on conflict (hour) do update set mwh = excluded.mwh", mwh)


def save_temperature(engine: Engine, celsius: pd.Series) -> None:
    _upsert(engine, "insert into temperature (hour, celsius) values (:hour, :value) "
                    "on conflict (hour) do update set celsius = excluded.celsius", celsius)


def save_forecast(engine: Engine, source: str, mwh: pd.Series, overwrite: bool = True) -> None:
    on_conflict = ("do update set mwh = excluded.mwh, created_at = now()" if overwrite else "do nothing")
    _upsert(engine, f"insert into forecasts (source, hour, mwh) values ('{source}', :hour, :value) "
                    f"on conflict (source, hour) {on_conflict}", mwh)


def save_summary(engine: Engine, day: date, summary: str, model: str) -> None:
    with engine.begin() as conn:
        conn.execute(text("insert into summaries (day, text, model) values (:day, :text, :model) "
                          "on conflict (day) do nothing"), {"day": day, "text": summary, "model": model})


def has_summary(engine: Engine, day: date) -> bool:
    with engine.connect() as conn:
        return conn.execute(text("select exists (select 1 from summaries where day = :day)"), {"day": day}).scalar()


def load(engine: Engine, table: str, column: str) -> pd.Series:
    with engine.connect() as conn:
        df = pd.read_sql(text(f"select hour, {column} from {table} order by hour"), conn, index_col="hour")
    return df[column]


def last_hour(engine: Engine, table: str) -> datetime | None:
    with engine.connect() as conn:
        return conn.execute(text(f"select max(hour) from {table}")).scalar()


def _upsert(engine: Engine, sql: str, series: pd.Series) -> None:
    rows = [{"hour": hour.to_pydatetime(), "value": float(value)} for hour, value in series.dropna().items()]
    if rows:
        with engine.begin() as conn:
            conn.execute(text(sql), rows)
