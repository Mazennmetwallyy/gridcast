"""Extract + load: pull raw data from the APIs into monthly Parquet files.

Layout (one file per month per source, overwritten on refresh, so loads are idempotent):

    data/raw/national_intensity/2025-01.parquet
    data/raw/national_generation/2025-01.parquet
    data/raw/regional_intensity/2025-01.parquet
    data/raw/regional_generation/2025-01.parquet
    data/raw/weather_d1/2025-01.parquet
    data/raw/eso_forecast_snapshots/2026-11-27T1200.parquet   (append-only)
    data/raw/weather_live/2026-11-27T1200.parquet             (append-only)

Months already on disk are skipped, except the most recent ones, which are
always re-pulled because the API back-fills actuals for a few days.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

from gridcast import api

log = logging.getLogger(__name__)

DATA_DIR = Path("data")
RAW = DATA_DIR / "raw"

# Earliest data pulled. Archived weather forecasts (Open-Meteo previous-runs)
# only exist from mid-February 2024, which bounds the forecasting window.
CARBON_START = date(2023, 1, 1)
WEATHER_START = date(2024, 2, 18)
# Use forecasts initialised two days before each hour (lead 48-71 h). A forecast issued
# at 10:00 covers hours up to 38 h ahead, so a "previous day 1" run (lead 24-47 h) could
# have been made *after* the issue time for the later hours: that would leak future
# information into the backtest. Two-day-old runs are always older than the issue time.
WEATHER_LAG_SUFFIX = "_previous_day2"
REFRESH_MONTHS = 2

# Weather points: big wind clusters (offshore and Scottish onshore) plus inland
# points for solar and heating demand.
WEATHER_SITES: dict[str, tuple[float, float]] = {
    "dogger_bank": (54.75, 1.90),
    "hornsea": (53.90, 1.80),
    "east_anglia_offshore": (52.40, 2.30),
    "moray_firth": (58.20, -3.00),
    "central_scotland": (55.90, -4.00),
    "irish_sea": (53.80, -3.60),
    "oxford": (51.75, -1.25),
    "london": (51.50, -0.12),
    "birmingham": (52.48, -1.90),
    "manchester": (53.48, -2.24),
}
WEATHER_VARS = ["wind_speed_100m", "shortwave_radiation", "temperature_2m"]


# --------------------------------------------------------------------------- parsing


def _ts(s: str) -> pd.Timestamp:
    return pd.Timestamp(s.replace("Z", "+00:00"))


def parse_national_intensity(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "period_start": [_ts(r["from"]) for r in rows],
            "forecast": [r["intensity"].get("forecast") for r in rows],
            "actual": [r["intensity"].get("actual") for r in rows],
            "intensity_index": [r["intensity"].get("index") for r in rows],
        },
    ).astype({"forecast": "Int64", "actual": "Int64"})


def parse_national_generation(rows: list[dict]) -> pd.DataFrame:
    out = [
        {"period_start": _ts(r["from"]), "fuel": g["fuel"], "perc": float(g["perc"])}
        for r in rows
        for g in r.get("generationmix", [])
    ]
    return pd.DataFrame(out, columns=["period_start", "fuel", "perc"])


def parse_regional(rows: list[dict]) -> tuple[pd.DataFrame, pd.DataFrame]:
    intensity, mix = [], []
    for r in rows:
        start = _ts(r["from"])
        for reg in r.get("regions", []):
            intensity.append(
                {
                    "period_start": start,
                    "region_id": int(reg["regionid"]),
                    "region": reg["shortname"],
                    "dno_region": reg.get("dnoregion"),
                    "forecast": reg["intensity"].get("forecast"),
                    "intensity_index": reg["intensity"].get("index"),
                }
            )
            for g in reg.get("generationmix", []):
                mix.append(
                    {
                        "period_start": start,
                        "region_id": int(reg["regionid"]),
                        "fuel": g["fuel"],
                        "perc": float(g["perc"]),
                    }
                )
    df_i = pd.DataFrame(intensity).astype({"forecast": "Int64"}) if intensity else pd.DataFrame()
    return df_i, pd.DataFrame(mix)


def parse_weather(by_site: dict[str, dict], suffix: str = "") -> pd.DataFrame:
    frames = []
    for site, hourly in by_site.items():
        df = pd.DataFrame({"time": pd.to_datetime(hourly["time"], utc=True)})
        df.insert(1, "site", site)
        for var in WEATHER_VARS:
            df[var] = pd.to_numeric(pd.Series(hourly[var + suffix]), errors="coerce")
        frames.append(df)
    return pd.concat(frames, ignore_index=True)


# --------------------------------------------------------------------------- helpers


def month_starts(first: date, last: date) -> list[date]:
    out, cur = [], first.replace(day=1)
    while cur <= last:
        out.append(cur)
        cur = (cur + timedelta(days=32)).replace(day=1)
    return out


def _month_bounds(m: date, today: date) -> tuple[datetime, datetime]:
    start = datetime(m.year, m.month, 1, tzinfo=timezone.utc)
    nxt = (m + timedelta(days=32)).replace(day=1)
    end = datetime(nxt.year, nxt.month, 1, tzinfo=timezone.utc)
    # never ask for the future
    cap = datetime(today.year, today.month, today.day, tzinfo=timezone.utc) + timedelta(days=1)
    return start, min(end, cap)


def _keep_month(df: pd.DataFrame, start: datetime, end: datetime, col: str) -> pd.DataFrame:
    if df.empty:
        return df
    keys = [c for c in ("period_start", "time", "region_id", "site", "fuel") if c in df.columns]
    df = df[(df[col] >= start) & (df[col] < end)]
    return df.drop_duplicates(subset=keys, keep="last").sort_values(keys).reset_index(drop=True)


def _write(df: pd.DataFrame, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    df.to_parquet(tmp, index=False)
    tmp.replace(path)


def _months_to_load(table: str, first: date, today: date, full: bool) -> list[date]:
    months = month_starts(first, today)
    recent = set(months[-REFRESH_MONTHS:])
    return [
        m
        for m in months
        if full or m in recent or not (RAW / table / f"{m:%Y-%m}.parquet").exists()
    ]


# --------------------------------------------------------------------------- loaders


def load_national(today: date, full: bool = False) -> int:
    n = 0
    for m in _months_to_load("national_intensity", CARBON_START, today, full):
        start, end = _month_bounds(m, today)
        rows_i: list[dict] = []
        rows_g: list[dict] = []
        for a, b in api.windows(start, end, api.NATIONAL_MAX_DAYS):
            rows_i += api.carbon("intensity", a, b)
            rows_g += api.carbon("generation", a, b)
        di = _keep_month(parse_national_intensity(rows_i), start, end, "period_start")
        dg = _keep_month(parse_national_generation(rows_g), start, end, "period_start")
        _write(di, RAW / "national_intensity" / f"{m:%Y-%m}.parquet")
        _write(dg, RAW / "national_generation" / f"{m:%Y-%m}.parquet")
        log.info("national %s: %d intensity rows, %d mix rows", f"{m:%Y-%m}", len(di), len(dg))
        n += len(di)
    return n


def load_regional(today: date, full: bool = False) -> int:
    n = 0
    for m in _months_to_load("regional_intensity", CARBON_START, today, full):
        start, end = _month_bounds(m, today)
        rows: list[dict] = []
        for a, b in api.windows(start, end, api.REGIONAL_MAX_DAYS):
            rows += api.carbon("regional/intensity", a, b)
        di, dg = parse_regional(rows)
        di = _keep_month(di, start, end, "period_start")
        dg = _keep_month(dg, start, end, "period_start")
        _write(di, RAW / "regional_intensity" / f"{m:%Y-%m}.parquet")
        _write(dg, RAW / "regional_generation" / f"{m:%Y-%m}.parquet")
        log.info("regional %s: %d rows", f"{m:%Y-%m}", len(di))
        n += len(di)
    return n


def load_weather_d1(today: date, full: bool = False) -> int:
    """Weather *forecasts issued two days before* each hour (no look-ahead leakage)."""
    n = 0
    variables = [v + WEATHER_LAG_SUFFIX for v in WEATHER_VARS]
    for m in _months_to_load("weather_d1", WEATHER_START, today, full):
        start, end = _month_bounds(m, today)
        first = max(start.date(), WEATHER_START)
        last = (end - timedelta(days=1)).date()
        by_site = api.open_meteo(api.PREVIOUS_RUNS_BASE, WEATHER_SITES, variables, first, last)
        df = parse_weather(by_site, suffix=WEATHER_LAG_SUFFIX)
        df = _keep_month(df, start, end, "time")
        _write(df, RAW / "weather_d1" / f"{m:%Y-%m}.parquet")
        log.info("weather_d1 %s: %d rows", f"{m:%Y-%m}", len(df))
        n += len(df)
    return n


def snapshot_live(now: datetime) -> tuple[Path, Path]:
    """Archive the ESO's 48h forecast and the current weather forecast, stamped with
    when they were issued. Over time this builds a genuine day-ahead record of the
    ESO forecast, which the API does not keep."""
    stamp = now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H%M")
    eso = parse_national_intensity(api.carbon_forecast_48h(now))[["period_start", "forecast"]]
    eso.insert(0, "issued_at", pd.Timestamp(now).tz_convert("UTC"))
    p1 = RAW / "eso_forecast_snapshots" / f"{stamp}.parquet"
    _write(eso, p1)

    by_site = api.open_meteo(api.FORECAST_BASE, WEATHER_SITES, WEATHER_VARS, forecast_days=3)
    wx = parse_weather(by_site)
    wx.insert(0, "issued_at", pd.Timestamp(now).tz_convert("UTC"))
    p2 = RAW / "weather_live" / f"{stamp}.parquet"
    _write(wx, p2)
    log.info("snapshot %s: %d ESO rows, %d weather rows", stamp, len(eso), len(wx))
    return p1, p2


LOADERS: dict[str, Callable[[date, bool], int]] = {
    "national": load_national,
    "regional": load_regional,
    "weather": load_weather_d1,
}
