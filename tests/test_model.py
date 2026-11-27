import numpy as np
import pandas as pd

from gridcast.model import (
    FEATURES,
    WEATHER_COLS,
    build_features,
    greenest_window_eval,
    issue_time_for,
)


def _history(days=20, seed=0):
    idx = pd.date_range("2025-03-01", periods=48 * days, freq="30min")
    rng = np.random.default_rng(seed)
    actual = pd.Series(
        150 + 50 * np.sin(np.arange(len(idx)) / 7) + rng.normal(0, 5, len(idx)), index=idx
    )
    return actual


def _weather(targets):
    return pd.DataFrame({c: 1.0 for c in WEATHER_COLS}, index=targets)


def test_issue_time_is_10utc_day_before():
    t = pd.Series(pd.to_datetime(["2025-03-10 00:00", "2025-03-10 23:30"]))
    assert list(issue_time_for(t)) == [pd.Timestamp("2025-03-09 10:00")] * 2


def test_features_never_use_data_after_issue_time():
    actual = _history()
    targets = pd.date_range("2025-03-15", periods=48, freq="30min")
    issued = issue_time_for(pd.Series(targets))
    base = build_features(targets, issued, actual, _weather(targets))

    # Scramble everything published after the issue time (09:00 on the 14th onwards).
    tampered = actual.copy()
    tampered[tampered.index > pd.Timestamp("2025-03-14 09:00")] = -999.0
    again = build_features(targets, issued, tampered, _weather(targets))
    pd.testing.assert_frame_equal(base, again)
    assert list(base.columns) == FEATURES


def test_same_slot_lag_uses_yesterday_only_when_already_known():
    actual = _history()
    targets = pd.DatetimeIndex(["2025-03-15 08:00", "2025-03-15 18:00"])
    issued = issue_time_for(pd.Series(targets))
    f = build_features(targets, issued, actual, _weather(targets))
    # 08:00 on the 14th is before the 09:00 cut-off: use it. 18:00 is not: go back 2 days.
    assert f["lag_same_slot"].iloc[0] == actual[pd.Timestamp("2025-03-14 08:00")]
    assert f["lag_same_slot"].iloc[1] == actual[pd.Timestamp("2025-03-13 18:00")]
    assert f["lead_hours"].tolist() == [22.0, 32.0]


def test_greenest_window_perfect_forecast_has_zero_excess():
    idx = pd.date_range("2025-03-01", periods=48 * 3, freq="30min")
    actual = 100 + 50 * np.cos(np.arange(len(idx)) * 2 * np.pi / 48)
    df = pd.DataFrame({"actual_gco2": actual, "perfect": actual, "flat": 1.0}, index=idx)
    assert greenest_window_eval(df, "perfect")["mean_excess_gco2"] == 0
    assert greenest_window_eval(df, "flat")["mean_excess_gco2"] > 0
