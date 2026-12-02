"""Downloads from the public data sources.

Every function takes an ``httpx.Client`` so tests can swap the network for a fake transport.
All timestamps are Portugal local wall-clock time (naive), which is how E-REDES publishes them.
"""

import io
from datetime import date, timedelta

import httpx
import pandas as pd

EREDES_URL = "https://e-redes.opendatasoft.com/api/explore/v2.1/catalog/datasets"
CONSUMPTION = "consumo-total-nacional"
OFFICIAL_FORECAST = "previsao-de-consumo"

ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
# shortcut: Lisbon and Porto, roughly weighted by population, stand in for the whole country;
# add more cities if the temperature signal turns out too coarse.
CITIES = [(38.72, -9.14, 0.6), (41.15, -8.61, 0.4)]


def eredes(client: httpx.Client, dataset: str, since: date) -> pd.Series:
    """15-minute energy in kWh from an E-REDES dataset, from ``since`` onwards."""
    response = client.get(
        f"{EREDES_URL}/{dataset}/exports/csv",
        params={"select": "datahora,total", "delimiter": ",", "where": f"datahora >= date'{since.isoformat()}'"},
        timeout=120,
    )
    response.raise_for_status()
    data = pd.read_csv(io.StringIO(response.content.decode("utf-8-sig")))
    # The "+00:00" suffix is misleading: values are local time (they follow DST), so drop it.
    hours = pd.to_datetime(data["datahora"].str[:19])
    return pd.Series(data["total"].to_numpy(), index=hours, name="kwh").sort_index()


def temperatures(client: httpx.Client, since: date) -> pd.Series:
    """Hourly temperature (°C): reanalysis for the past, the forecast model for the last week and next days."""
    recent = _open_meteo(client, FORECAST_URL, {"past_days": 7, "forecast_days": 3})
    parts = [recent]
    archive_end = recent.index.min().date() - timedelta(days=1)
    if since <= archive_end:
        parts.insert(0, _open_meteo(client, ARCHIVE_URL, {"start_date": since, "end_date": archive_end}))
    series = pd.concat(parts)
    return series[~series.index.duplicated(keep="last")].dropna()


def _open_meteo(client: httpx.Client, url: str, params: dict) -> pd.Series:
    response = client.get(
        url,
        params={
            "latitude": ",".join(str(lat) for lat, _, _ in CITIES),
            "longitude": ",".join(str(lon) for _, lon, _ in CITIES),
            "hourly": "temperature_2m",
            "timezone": "Europe/Lisbon",
            **params,
        },
        timeout=60,
    )
    response.raise_for_status()
    series = [
        pd.Series(place["hourly"]["temperature_2m"], index=pd.to_datetime(place["hourly"]["time"]), dtype=float)
        for place in response.json()
    ]
    weighted = sum(s * weight for s, (_, _, weight) in zip(series, CITIES, strict=True))
    return weighted.rename("celsius")
