import httpx
import pandas as pd

from gridcast import explain

EMPTY = pd.Series(dtype=float, index=pd.DatetimeIndex([]))


def day(date: str, values) -> pd.Series:
    return pd.Series(values, index=pd.date_range(date, periods=24, freq="h"), dtype=float)


def test_facts_compare_with_the_same_weekday_and_explain_the_weather():
    forecast = day("2026-12-03", [5000.0] * 23 + [9000.0])  # 124 GWh, peak at 23:00
    consumption = day("2026-11-26", [5000.0] * 24)  # 120 GWh last Thursday
    temperature = pd.concat([day("2026-11-26", [12.0] * 24), day("2026-12-03", [9.0] * 24)])

    assert explain.facts(forecast, consumption, temperature) == [
        "Tomorrow is Thursday 03 December, a working day.",
        "Forecast consumption: 124 GWh, 3% more than last Thursday.",
        "It will be 3 °C colder than last Thursday (about 9 °C on average), so more heating is expected.",
        "Demand peaks at 23:00.",
    ]


def test_facts_name_holidays_and_cope_with_missing_history():
    forecast = day("2026-12-25", [5000.0] * 24)
    lines = explain.facts(forecast, EMPTY, EMPTY)
    assert lines[0] == "Tomorrow is Friday 25 December, a public holiday (Christmas Day)."
    assert lines[1] == "Forecast consumption: 120 GWh."
    assert len(lines) == 3  # no temperature comparison without data


def test_warmer_summer_days_mean_more_air_conditioning():
    forecast = day("2026-07-16", [5000.0] * 24)
    temperature = pd.concat([day("2026-07-09", [24.0] * 24), day("2026-07-16", [30.0] * 24)])
    lines = explain.facts(forecast, EMPTY, temperature)
    assert "so more air conditioning is expected" in lines[2]


def test_grounded_accepts_rephrasing_but_not_invented_numbers():
    lines = ["Tomorrow is Thursday 03 December, a working day.", "Forecast consumption: 170 GWh.", "Peaks at 20:00."]
    assert explain.grounded("On Thursday, December 3, Portugal will use 170 GWh, peaking at 20:00.", lines)
    assert not explain.grounded("Portugal will use 170 GWh, 5% more than usual.", lines)


def fake_ollama(response: httpx.Response) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"status": "success"}) if request.url.path == "/api/pull" else response

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_summarize_returns_the_model_text():
    with fake_ollama(httpx.Response(200, json={"response": " Usage will be 170 GWh. \n"})) as client:
        assert explain.summarize(client, "http://ollama", ["Forecast: 170 GWh."]) == "Usage will be 170 GWh."


def test_summarize_drops_hallucinations_and_errors():
    with fake_ollama(httpx.Response(200, json={"response": "Usage will be 999 GWh."})) as client:
        assert explain.summarize(client, "http://ollama", ["Forecast: 170 GWh."]) is None
    with fake_ollama(httpx.Response(500)) as client:
        assert explain.summarize(client, "http://ollama", ["Forecast: 170 GWh."]) is None
