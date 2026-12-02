"""PostgreSQL access with SQLAlchemy Core."""

import os
from datetime import datetime
from pathlib import Path

import pandas as pd
from sqlalchemy import Engine, create_engine, text

DEFAULT_URL = "postgresql+psycopg://gridcast:gridcast@localhost:5433/gridcast"


def engine_from_env() -> Engine:
    return create_engine(os.environ.get("DATABASE_URL", DEFAULT_URL))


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
