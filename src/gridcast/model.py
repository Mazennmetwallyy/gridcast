"""Day-ahead forecasting of national carbon intensity.

Problem set-up (mirrors how a day-ahead forecast is actually used):

* A forecast is *issued* at 10:00 UTC on day D.
* It covers all 48 half-hours of day D+1 (UTC), i.e. lead times of 14 to 38 hours.
* It may only use information available at issue time: actuals before 10:00 on D,
  and weather forecasts initialised two days before each target hour (Open-Meteo
  "previous day 2" runs), which always predate the issue time.

Evaluation is a rolling-origin backtest: for each test month the model is retrained
on everything that would have been known when that month's first forecast was issued.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import holidays
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from gridcast.ingest import DATA_DIR

log = logging.getLogger(__name__)

DB_PATH = DATA_DIR / "gridcast.duckdb"
BACKTEST_DIR = DATA_DIR / "backtest"
PRED_DIR = DATA_DIR / "predictions"

ISSUE_HOUR_UTC = 10
TEST_START = pd.Timestamp("2026-01-01")
HALF_HOUR = pd.Timedelta(minutes=30)

WEATHER_COLS = [
    "wind_offshore_ms",
    "wind_scotland_ms",
    "wind_power_proxy",
    "solar_wm2",
    "temperature_c",
]
FEATURES = [
    "hour_local",
    "iso_dow",
    "is_holiday",
    "doy_sin",
    "doy_cos",
    "lead_hours",
    *WEATHER_COLS,
    "wind_power_day_mean",
    "solar_day_mean",
    "lag_same_slot",
    "lag_week",
    "last_actual",
    "mean_24h",
]

_UK_HOLIDAYS = holidays.UK(subdiv="ENG", years=range(2022, 2031))


# --------------------------------------------------------------------------- data


def connect() -> duckdb.DuckDBPyConnection:
    return duckdb.connect(str(DB_PATH), read_only=True)


def load_history(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """National half-hours on a complete 30-minute grid (missing periods become NaN)."""
    df = con.execute(
        f"""
        select period_start_utc, actual_gco2, eso_forecast_gco2, {", ".join(WEATHER_COLS)}
        from fct_national_halfhour
        order by period_start_utc
        """
    ).df()
    df = df.set_index("period_start_utc")
    grid = pd.date_range(df.index.min(), df.index.max(), freq="30min")
    return df.reindex(grid).rename_axis("period_start_utc")


def issue_time_for(target: pd.Series) -> pd.Series:
    """Issue time of the day-ahead forecast covering each target period."""
    return target.dt.floor("D") - pd.Timedelta(days=1) + pd.Timedelta(hours=ISSUE_HOUR_UTC)


# --------------------------------------------------------------------------- features


def build_features(
    targets: pd.DatetimeIndex,
    issued: pd.Series,
    actual: pd.Series,
    weather: pd.DataFrame,
) -> pd.DataFrame:
    """Feature matrix for target periods, using only data known at each issue time.

    ``actual`` is the history of actual intensity on a 30-min grid. ``weather`` holds
    the weather features for each target period (same index as ``targets``).
    """
    t = pd.Series(targets, index=targets)
    issued = pd.Series(issued.to_numpy(), index=targets)
    # Last half-hour whose actual is safely published at issue time.
    last_known = issued - pd.Timedelta(hours=1)

    def at(ts: pd.Series) -> np.ndarray:
        return actual.reindex(ts.to_numpy()).to_numpy(dtype=float)

    t_minus_1d = t - pd.Timedelta(days=1)
    same_slot = np.where(
        (t_minus_1d <= last_known).to_numpy(), at(t_minus_1d), at(t - pd.Timedelta(days=2))
    )
    roll24 = actual.rolling("24h", min_periods=24).mean()

    local = targets.tz_localize("UTC").tz_convert("Europe/London")
    doy = local.dayofyear.to_numpy()
    feats = pd.DataFrame(
        {
            "hour_local": local.hour + local.minute / 60,
            "iso_dow": local.dayofweek + 1,
            "is_holiday": [d in _UK_HOLIDAYS for d in local.date],
            "doy_sin": np.sin(2 * np.pi * doy / 365.25),
            "doy_cos": np.cos(2 * np.pi * doy / 365.25),
            "lead_hours": ((t - issued) / pd.Timedelta(hours=1)).to_numpy(),
            "lag_same_slot": same_slot,
            "lag_week": at(t - pd.Timedelta(days=7)),
            "last_actual": at(last_known),
            "mean_24h": roll24.reindex(last_known.to_numpy()).to_numpy(),
        },
        index=targets,
    )
    for col in WEATHER_COLS:
        feats[col] = weather[col].to_numpy()
    day = targets.floor("D")
    feats["wind_power_day_mean"] = feats.groupby(day)["wind_power_proxy"].transform("mean")
    feats["solar_day_mean"] = feats.groupby(day)["solar_wm2"].transform("mean")
    feats["is_holiday"] = feats["is_holiday"].astype(int)
    return feats[FEATURES]


def history_frame(hist: pd.DataFrame) -> pd.DataFrame:
    """Features + target for every historical period that has weather and an actual."""
    rows = hist.dropna(subset=["actual_gco2", "wind_offshore_ms"])
    targets = pd.DatetimeIndex(rows.index)
    issued = issue_time_for(pd.Series(targets))
    feats = build_features(targets, issued, hist["actual_gco2"], rows[WEATHER_COLS])
    feats["actual_gco2"] = rows["actual_gco2"].to_numpy()
    feats["eso_final_gco2"] = rows["eso_forecast_gco2"].to_numpy()
    feats["issued_at"] = issued.to_numpy()
    return feats


def make_model() -> HistGradientBoostingRegressor:
    return HistGradientBoostingRegressor(
        loss="absolute_error",
        learning_rate=0.05,
        max_iter=600,
        max_leaf_nodes=31,
        min_samples_leaf=40,
        l2_regularization=1.0,
        categorical_features=[FEATURES.index("iso_dow")],
        random_state=0,
    )


# --------------------------------------------------------------------------- backtest


@dataclass
class Scores:
    mae: float
    rmse: float
    n: int


def score(pred: pd.Series, actual: pd.Series) -> Scores:
    m = pred.notna() & actual.notna()
    err = pred[m] - actual[m]
    return Scores(float(err.abs().mean()), float(np.sqrt((err**2).mean())), int(m.sum()))


def greenest_window_eval(df: pd.DataFrame, col: str, width: int = 6) -> dict[str, float]:
    """Pick the cleanest 3-hour window of each day using a forecast column, and see how
    clean that window actually turned out compared with the best window in hindsight."""
    excess, hits = [], []
    for _, day in df.groupby(df.index.floor("D")):
        if len(day) != 48 or day[col].isna().any():
            continue
        chosen = int(day[col].rolling(width).mean().to_numpy()[width - 1 :].argmin())
        actual_roll = day["actual_gco2"].rolling(width).mean().to_numpy()[width - 1 :]
        best = float(actual_roll.min())
        got = float(actual_roll[chosen])
        excess.append(got - best)
        hits.append(got - best <= 5)
    return {
        "days": len(excess),
        "mean_excess_gco2": round(float(np.mean(excess)), 2),
        "within_5g_rate": round(float(np.mean(hits)), 3),
    }


def run_backtest() -> dict:
    con = connect()
    hist = load_history(con)
    frame = history_frame(hist)
    last_full_day = frame.index.max().floor("D")
    frame = frame[frame.index < last_full_day]  # drop the partial latest day

    preds = []
    months = pd.date_range(TEST_START, frame.index.max(), freq="MS")
    for m in months:
        test = frame[(frame.index >= m) & (frame.index < m + pd.offsets.MonthBegin(1))]
        if test.empty:
            continue
        cutoff = test["issued_at"].min() - pd.Timedelta(hours=1)
        train = frame[frame.index <= cutoff]
        model = make_model().fit(train[FEATURES], train["actual_gco2"])
        out = test[["actual_gco2", "eso_final_gco2", "lag_same_slot", "lag_week"]].copy()
        out["model_gco2"] = model.predict(test[FEATURES])
        preds.append(out)
        log.info("backtest %s: train %d rows, test %d rows", f"{m:%Y-%m}", len(train), len(test))

    res = pd.concat(preds).rename_axis("period_start_utc")
    BACKTEST_DIR.mkdir(parents=True, exist_ok=True)
    res.to_parquet(BACKTEST_DIR / "predictions.parquet")

    a = res["actual_gco2"]
    methods = {
        "gridcast_model": "model_gco2",
        "persistence_same_slot": "lag_same_slot",
        "persistence_last_week": "lag_week",
        "eso_final_forecast": "eso_final_gco2",
    }
    summary: dict = {
        "test_start": str(res.index.min()),
        "test_end": str(res.index.max()),
        "issue_hour_utc": ISSUE_HOUR_UTC,
        "methods": {},
    }
    for name, col in methods.items():
        s = score(res[col], a)
        summary["methods"][name] = {
            "mae_gco2": round(s.mae, 2),
            "rmse_gco2": round(s.rmse, 2),
            "periods": s.n,
            "greenest_window": greenest_window_eval(res, col),
        }
    base = summary["methods"]["persistence_same_slot"]["mae_gco2"]
    summary["skill_vs_persistence"] = round(
        1 - summary["methods"]["gridcast_model"]["mae_gco2"] / base, 3
    )
    monthly = (
        res.assign(month=res.index.to_period("M").astype(str))
        .groupby("month")
        .apply(
            lambda g: pd.Series(
                {
                    "model": (g["model_gco2"] - g["actual_gco2"]).abs().mean(),
                    "persistence": (g["lag_same_slot"] - g["actual_gco2"]).abs().mean(),
                    "eso_final": (g["eso_final_gco2"] - g["actual_gco2"]).abs().mean(),
                }
            ),
            include_groups=False,
        )
        .round(2)
    )
    summary["monthly_mae"] = monthly.reset_index().to_dict(orient="records")

    final = make_model().fit(frame[FEATURES], frame["actual_gco2"])
    summary["feature_importance"] = permutation_importance_summary(final, frame.tail(48 * 60))

    (BACKTEST_DIR / "metrics.json").write_text(json.dumps(summary, indent=2))
    log.info("backtest summary: %s", json.dumps(summary["methods"], indent=1))
    return summary


def permutation_importance_summary(model, sample: pd.DataFrame) -> list[dict]:
    from sklearn.inspection import permutation_importance

    r = permutation_importance(
        model,
        sample[FEATURES],
        sample["actual_gco2"],
        scoring="neg_mean_absolute_error",
        n_repeats=5,
        random_state=0,
    )
    order = np.argsort(-r.importances_mean)
    return [
        {"feature": FEATURES[i], "mae_increase_gco2": round(float(r.importances_mean[i]), 2)}
        for i in order
    ]


# --------------------------------------------------------------------------- live


def predict_latest(now: datetime | None = None) -> Path:
    """Forecast tomorrow (UTC) from the latest archived weather run and save it with the
    ESO's day-ahead forecast for the same periods, so both can be scored later."""
    now = now or datetime.now(timezone.utc)
    con = connect()
    hist = load_history(con)
    frame = history_frame(hist)
    model = make_model().fit(frame[FEATURES], frame["actual_gco2"])

    issued_at = con.execute(
        "select max(issued_at_utc) from intermediate.int_weather_live_halfhour"
    ).fetchone()[0]
    issued_at = pd.Timestamp(issued_at)
    tomorrow = issued_at.floor("D") + pd.Timedelta(days=1)
    targets = pd.date_range(tomorrow, periods=48, freq="30min")
    wx = (
        con.execute(
            f"""
            select period_start_utc, {", ".join(WEATHER_COLS)}
            from intermediate.int_weather_live_halfhour
            where issued_at_utc = ?
            """,
            [issued_at.to_pydatetime()],
        )
        .df()
        .set_index("period_start_utc")
        .reindex(targets)
    )
    issued = pd.Series([issued_at] * len(targets))
    feats = build_features(targets, issued, hist["actual_gco2"], wx)
    eso = (
        con.execute(
            """
            select period_start_utc, eso_forecast_gco2
            from staging.stg_eso_forecast_snapshots
            where issued_at_utc = (
                select max(issued_at_utc) from staging.stg_eso_forecast_snapshots
            )
            """
        )
        .df()
        .set_index("period_start_utc")
        .reindex(targets)
    )
    out = pd.DataFrame(
        {
            "issued_at": issued_at,
            "model_gco2": model.predict(feats),
            "eso_dayahead_gco2": eso["eso_forecast_gco2"].to_numpy(dtype=float),
        },
        index=targets.rename("period_start_utc"),
    )
    PRED_DIR.mkdir(parents=True, exist_ok=True)
    path = PRED_DIR / f"{tomorrow:%Y-%m-%d}.parquet"
    out.to_parquet(path)
    log.info("saved forecast for %s (issued %s) to %s", f"{tomorrow:%Y-%m-%d}", issued_at, path)
    return path


def live_track_record(con: duckdb.DuckDBPyConnection) -> pd.DataFrame:
    """Join every saved live forecast with the actuals that have arrived since."""
    files = sorted(PRED_DIR.glob("*.parquet"))
    if not files:
        return pd.DataFrame()
    preds = pd.concat(pd.read_parquet(f) for f in files)
    act = con.execute(
        "select period_start_utc, actual_gco2 from fct_national_halfhour "
        "where actual_gco2 is not null"
    ).df()
    act = act.set_index("period_start_utc")["actual_gco2"]
    preds["actual_gco2"] = act.reindex(preds.index).to_numpy(dtype=float)
    return preds
