"""Thin HTTP clients for the two public data sources.

* National Grid ESO Carbon Intensity API (https://carbonintensity.org.uk), no key.
* Open-Meteo forecast APIs (https://open-meteo.com), no key.

Both are free services, so the client retries politely and never hammers them.
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from datetime import date, datetime, timedelta, timezone

import requests

CARBON_BASE = "https://api.carbonintensity.org.uk"
PREVIOUS_RUNS_BASE = "https://previous-runs-api.open-meteo.com/v1/forecast"
FORECAST_BASE = "https://api.open-meteo.com/v1/forecast"

# Max range the Carbon Intensity API accepts per request, in days.
NATIONAL_MAX_DAYS = 30
REGIONAL_MAX_DAYS = 13

_session = requests.Session()
_session.headers["User-Agent"] = "gridcast/0.1 (open-source data pipeline)"


def get_json(url: str, params: dict | None = None, retries: int = 4) -> dict | list:
    """GET a URL and decode JSON, retrying on network errors and 5xx/429."""
    delay = 2.0
    for attempt in range(retries + 1):
        try:
            resp = _session.get(url, params=params, timeout=60)
            if resp.status_code < 500 and resp.status_code != 429:
                resp.raise_for_status()
                return resp.json()
            err: Exception = requests.HTTPError(f"{resp.status_code} for {resp.url}")
        except (requests.ConnectionError, requests.Timeout) as exc:
            err = exc
        if attempt == retries:
            raise err
        time.sleep(delay)
        delay *= 2
    raise AssertionError("unreachable")


def iso_z(ts: datetime) -> str:
    return ts.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")


def windows(start: datetime, end: datetime, max_days: int) -> Iterator[tuple[datetime, datetime]]:
    """Split [start, end) into consecutive windows no longer than max_days."""
    cur = start
    step = timedelta(days=max_days)
    while cur < end:
        nxt = min(cur + step, end)
        yield cur, nxt
        cur = nxt


def carbon(path: str, start: datetime, end: datetime) -> list[dict]:
    """Call a Carbon Intensity range endpoint such as ``intensity`` or ``generation``.

    The API treats the window as inclusive and returns the half-hour that *ends*
    at ``start`` as well, so callers dedupe and filter by period start.
    """
    payload = get_json(f"{CARBON_BASE}/{path}/{iso_z(start)}/{iso_z(end)}")
    assert isinstance(payload, dict)
    return payload.get("data", [])


def carbon_forecast_48h(now: datetime) -> list[dict]:
    """The ESO's current national forecast for the next 48 hours."""
    payload = get_json(f"{CARBON_BASE}/intensity/{iso_z(now)}/fw48h")
    assert isinstance(payload, dict)
    return payload.get("data", [])


def open_meteo(
    base: str,
    sites: dict[str, tuple[float, float]],
    variables: list[str],
    start: date | None = None,
    end: date | None = None,
    forecast_days: int | None = None,
) -> dict[str, dict]:
    """Fetch hourly variables for several sites in one request. Returns {site: hourly}."""
    names = list(sites)
    params: dict[str, str | int] = {
        "latitude": ",".join(str(sites[n][0]) for n in names),
        "longitude": ",".join(str(sites[n][1]) for n in names),
        "hourly": ",".join(variables),
        "timezone": "UTC",
        "wind_speed_unit": "ms",
    }
    if start and end:
        params["start_date"] = start.isoformat()
        params["end_date"] = end.isoformat()
    if forecast_days:
        params["forecast_days"] = forecast_days
    payload = get_json(base, params)
    if isinstance(payload, dict):
        payload = [payload]
    return {name: item["hourly"] for name, item in zip(names, payload, strict=True)}
