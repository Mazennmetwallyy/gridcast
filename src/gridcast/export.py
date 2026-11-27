"""Write the small JSON files the static dashboard reads (site/data/*.json)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from gridcast.model import BACKTEST_DIR, PRED_DIR, connect, live_track_record

log = logging.getLogger(__name__)

SITE_DATA = Path("site/data")


def _records(df: pd.DataFrame) -> list[dict]:
    df = df.copy()
    for col in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[col]):
            df[col] = df[col].dt.strftime("%Y-%m-%dT%H:%M")
        elif df[col].dtype == object and len(df) and hasattr(df[col].iloc[0], "isoformat"):
            df[col] = df[col].map(lambda v: v.isoformat() if v is not None else None)
    df = df.replace({np.nan: None})
    return df.to_dict(orient="records")


def _dump(name: str, obj) -> None:
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / name).write_text(json.dumps(obj, separators=(",", ":"), default=str))


def export_site() -> None:
    con = connect()
    q = lambda sql, *p: con.execute(sql, list(p)).df()  # noqa: E731

    monthly = q("select * from mart_monthly_trend order by month")
    _dump("monthly.json", _records(monthly))

    daily = q(
        """
        select * from mart_daily_national
        where date_local >= (select max(date_local) from mart_daily_national) - interval 400 day
        order by date_local
        """
    )
    _dump("daily.json", _records(daily))

    stripes = q("select date_local, avg_gco2 from mart_daily_national order by date_local")
    _dump("stripes.json", _records(stripes))

    profile = q(
        "select region_name, season, hour_local, avg_gco2, renewable_pct "
        "from mart_region_hour_profile order by region_name, season, hour_local"
    )
    _dump("profile.json", _records(profile))

    latest_regions = q(
        """
        select region_name, forecast_gco2, intensity_index, renewable_pct, wind_pct, solar_pct,
               gas_pct, nuclear_pct, imports_pct, period_start_local
        from fct_regional_halfhour
        where period_start_utc = (
            select max(period_start_utc) from fct_regional_halfhour
            where period_start_utc <= now()::timestamp
        )
        order by forecast_gco2
        """
    )
    _dump("regions_now.json", _records(latest_regions))

    greenest = q(
        """
        select * from mart_home_greenest_window
        where date_local >= (select max(date_local) from mart_home_greenest_window)
                            - interval 60 day
        order by date_local
        """
    )
    _dump("greenest.json", _records(greenest))

    eso_acc = q(
        """
        select hour_local,
               round(avg(mae_gco2), 2) as mae_gco2,
               round(avg(bias_gco2), 2) as bias_gco2
        from mart_eso_forecast_accuracy
        where month >= (select max(month) from mart_eso_forecast_accuracy) - interval 12 month
        group by hour_local order by hour_local
        """
    )
    _dump("eso_accuracy.json", _records(eso_acc))

    # ---- backtest
    metrics_path = BACKTEST_DIR / "metrics.json"
    backtest: dict = json.loads(metrics_path.read_text()) if metrics_path.exists() else {}
    preds_path = BACKTEST_DIR / "predictions.parquet"
    if preds_path.exists():
        bt = pd.read_parquet(preds_path)
        sample = bt[bt.index >= bt.index.max().floor("D") - pd.Timedelta(days=21)]
        backtest["sample"] = _records(
            sample.reset_index()[
                ["period_start_utc", "actual_gco2", "model_gco2", "lag_same_slot"]
            ].round(1)
        )
    _dump("backtest.json", backtest)

    # ---- live forecast + track record
    recent = q(
        """
        select period_start_utc, actual_gco2, eso_forecast_gco2
        from fct_national_halfhour
        where period_start_utc >= (select max(period_start_utc) from fct_national_halfhour
                                   where actual_gco2 is not null) - interval 2 day
        order by period_start_utc
        """
    )
    files = sorted(PRED_DIR.glob("*.parquet"))
    forecast: dict = {"recent": _records(recent)}
    if files:
        latest = pd.read_parquet(files[-1]).reset_index()
        forecast["issued_at"] = str(latest["issued_at"].iloc[0])
        forecast["periods"] = _records(
            latest[["period_start_utc", "model_gco2", "eso_dayahead_gco2"]].round(1)
        )
    track = live_track_record(con)
    if not track.empty:
        done = track.dropna(subset=["actual_gco2"])
        both = done.dropna(subset=["eso_dayahead_gco2"])
        forecast["track_record"] = {
            "days": int(done.index.floor("D").nunique()),
            "periods": len(done),
            "model_mae_gco2": round(float((done.model_gco2 - done.actual_gco2).abs().mean()), 2)
            if len(done)
            else None,
            "eso_dayahead_mae_gco2": round(
                float((both.eso_dayahead_gco2 - both.actual_gco2).abs().mean()), 2
            )
            if len(both)
            else None,
        }
    _dump("forecast.json", forecast)

    # ---- headline numbers
    head = q(
        """
        with y as (
            select year(date_local) as yr, avg(avg_gco2) as g, avg(renewable_pct) as r,
                   count(*) as days
            from mart_daily_national group by 1
        )
        select * from y order by yr
        """
    )
    last_coal = con.execute(
        # >= 1% so a few stray 0.4% readings after the last plant closed are ignored
        "select max(period_start_local) from fct_national_halfhour where coal_pct >= 1"
    ).fetchone()[0]
    rows = con.execute(
        "select count(*) from fct_national_halfhour where actual_gco2 is not null"
    ).fetchone()[0]
    _dump(
        "summary.json",
        {
            "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
            "national_periods": int(rows),
            "years": _records(head.round(1)),
            "last_coal_period_local": str(last_coal) if last_coal else None,
            "home_region": con.execute(
                "select region_name from dim_region where is_home_region"
            ).fetchone()[0],
        },
    )
    log.info("exported dashboard data to %s", SITE_DATA)
