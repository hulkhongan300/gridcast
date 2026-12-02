"""Plain-language summary of a forecast, written by a small local LLM served by Ollama.

Small models get reasoning wrong ("warm" on a cold day, invented deltas), so every fact, including
its consequence ("colder, so more heating"), is worked out here and the model only rephrases it.
A summary that mentions any number missing from the facts is thrown away.
"""

import logging
import re

import holidays
import httpx
import pandas as pd

log = logging.getLogger(__name__)

MODEL = "qwen3:0.6b"
PROMPT = (
    "Write a short paragraph (two sentences, under 60 words) for the general public explaining tomorrow's "
    "electricity consumption forecast for Portugal. Write in English. Use only the facts below and do not "
    "add any other numbers.\n\n"
)
NUMBER = re.compile(r"\d+(?:[.,:]\d+)?")


def facts(forecast: pd.Series, consumption: pd.Series, temperature: pd.Series) -> list[str]:
    """Sentences describing tomorrow's forecast (24 hourly MWh values) against the same weekday last week."""
    day = forecast.index[0].normalize()
    week_ago = day - pd.Timedelta(days=7)
    weekday = f"{day:%A}"

    holiday = holidays.Portugal(years=day.year, language="en_US").get(day.date())
    kind = f"a public holiday ({holiday})" if holiday else "a weekend day" if day.day_of_week >= 5 else "a working day"
    lines = [f"Tomorrow is {day:%A %d %B}, {kind}."]

    total = forecast.sum()
    last_week = consumption[consumption.index.normalize() == week_ago]
    if len(last_week) == 24:
        change = (total / last_week.sum() - 1) * 100
        compared = ("about the same as" if round(change) == 0
                    else f"{abs(change):.0f}% {'more' if change > 0 else 'less'} than")
        lines.append(f"Forecast consumption: {total / 1000:.0f} GWh, {compared} last {weekday}.")
    else:
        lines.append(f"Forecast consumption: {total / 1000:.0f} GWh.")

    now, then = (temperature[temperature.index.normalize() == d].mean() for d in (day, week_ago))
    if pd.notna(now) and pd.notna(then):
        diff = now - then
        if round(diff) == 0:
            lines.append(f"The temperature will be similar to last {weekday}, about {now:.0f} °C on average.")
        else:
            # Below ~18 °C demand follows heating, above it air conditioning.
            if now < 18:
                effect = "more heating" if diff < 0 else "less heating"
            else:
                effect = "more air conditioning" if diff > 0 else "less air conditioning"
            lines.append(f"It will be {abs(diff):.0f} °C {'colder' if diff < 0 else 'warmer'} than last {weekday} "
                         f"(about {now:.0f} °C on average), so {effect} is expected.")

    lines.append(f"Demand peaks at {forecast.idxmax():%H:%M}.")
    return lines


def grounded(text: str, lines: list[str]) -> bool:
    """True when every number in ``text`` also appears in the facts."""
    def numbers(s: str) -> set[str]:
        return {n.lstrip("0") or "0" for n in NUMBER.findall(s)}

    return numbers(text) <= numbers(" ".join(lines))


def summarize(client: httpx.Client, ollama_url: str, lines: list[str]) -> str | None:
    """Asks the local model for a summary; returns None (and logs why) instead of failing the pipeline."""
    try:
        client.post(f"{ollama_url}/api/pull", json={"model": MODEL, "stream": False}, timeout=900).raise_for_status()
        response = client.post(
            f"{ollama_url}/api/generate",
            json={"model": MODEL, "prompt": PROMPT + "\n".join(f"- {line}" for line in lines),
                  "stream": False, "think": False, "options": {"temperature": 0.2}},
            timeout=300,
        )
        response.raise_for_status()
        text = response.json()["response"].strip()
    except (httpx.HTTPError, KeyError, ValueError) as error:
        log.warning("No summary: the local model failed: %s", error)
        return None
    if not grounded(text, lines):
        log.warning("No summary: the model added numbers that are not in the facts: %r", text)
        return None
    return text
