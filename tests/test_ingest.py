from datetime import date, datetime, timezone

import pandas as pd

from gridcast import api, ingest

NATIONAL = [
    {
        "from": "2025-01-01T00:00Z",
        "to": "2025-01-01T00:30Z",
        "intensity": {"forecast": 49, "actual": 55, "index": "low"},
    },
    {
        "from": "2025-01-01T00:30Z",
        "to": "2025-01-01T01:00Z",
        "intensity": {"forecast": 52, "actual": None, "index": "low"},
    },
]


def test_windows_cover_range_without_overlap():
    start = datetime(2025, 1, 1, tzinfo=timezone.utc)
    end = datetime(2025, 3, 1, tzinfo=timezone.utc)
    w = list(api.windows(start, end, 30))
    assert w[0][0] == start and w[-1][1] == end
    assert all(a[1] == b[0] for a, b in zip(w, w[1:], strict=False))
    assert all((b - a).days <= 30 for a, b in w)


def test_parse_national_keeps_missing_actual_as_null():
    df = ingest.parse_national_intensity(NATIONAL)
    assert list(df["forecast"]) == [49, 52]
    assert df["actual"].isna().tolist() == [False, True]
    assert str(df["period_start"].dt.tz) == "UTC"


def test_parse_regional_splits_intensity_and_mix():
    rows = [
        {
            "from": "2025-01-01T00:00Z",
            "regions": [
                {
                    "regionid": 14,
                    "dnoregion": "UKPN South East",
                    "shortname": "South East England",
                    "intensity": {"forecast": 120, "index": "moderate"},
                    "generationmix": [
                        {"fuel": "wind", "perc": 60.0},
                        {"fuel": "gas", "perc": 40.0},
                    ],
                }
            ],
        }
    ]
    inten, mix = ingest.parse_regional(rows)
    assert inten.loc[0, "region"] == "South East England"
    assert set(mix["fuel"]) == {"wind", "gas"}


def test_keep_month_filters_and_dedupes():
    df = ingest.parse_national_intensity(NATIONAL * 2)
    start = datetime(2025, 1, 1, 0, 30, tzinfo=timezone.utc)
    end = datetime(2025, 2, 1, tzinfo=timezone.utc)
    out = ingest._keep_month(df, start, end, "period_start")
    assert len(out) == 1
    assert out.loc[0, "period_start"] == pd.Timestamp("2025-01-01T00:30Z")


def test_months_to_load_refreshes_recent_months(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "RAW", tmp_path)
    (tmp_path / "t").mkdir()
    for m in ["2026-09", "2026-10", "2026-11"]:
        (tmp_path / "t" / f"{m}.parquet").touch()
    got = ingest._months_to_load("t", date(2026, 8, 1), date(2026, 11, 27), full=False)
    # August is missing, Oct + Nov are always refreshed, September is cached.
    assert got == [date(2026, 8, 1), date(2026, 10, 1), date(2026, 11, 1)]
