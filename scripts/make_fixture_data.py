"""Write a small synthetic raw dataset (same schemas as the real ingest) so CI can
run the whole dbt build + tests without calling any external API."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

from gridcast.ingest import WEATHER_SITES, WEATHER_VARS

FUELS = ["biomass", "coal", "imports", "gas", "nuclear", "other", "hydro", "solar", "wind"]
REGIONS = {i: f"Region {i}" for i in range(1, 19)}
REGIONS[14] = "South East England"


def main(root: Path) -> None:
    rng = np.random.default_rng(0)
    idx = pd.date_range("2026-01-01", "2026-02-28 23:30", freq="30min", tz="UTC")
    n = len(idx)
    actual = (180 + 60 * np.sin(np.arange(n) * 2 * np.pi / 48) + rng.normal(0, 10, n)).round()
    actual = actual.clip(20, 400).astype(int)

    def write(table: str, df: pd.DataFrame, key: str) -> None:
        out = root / table
        out.mkdir(parents=True, exist_ok=True)
        for month, part in df.groupby(df[key].dt.strftime("%Y-%m")):
            part.to_parquet(out / f"{month}.parquet", index=False)

    write(
        "national_intensity",
        pd.DataFrame(
            {
                "period_start": idx,
                "forecast": pd.array(actual + rng.integers(-8, 9, n), dtype="Int64"),
                "actual": pd.array(actual, dtype="Int64"),
                "intensity_index": np.where(actual < 150, "low", "moderate"),
            }
        ),
        "period_start",
    )

    shares = rng.dirichlet(np.ones(len(FUELS)), n) * 100
    gen = pd.DataFrame(
        [
            {"period_start": t, "fuel": f, "perc": float(shares[i, j])}
            for i, t in enumerate(idx)
            for j, f in enumerate(FUELS)
        ]
    )
    write("national_generation", gen, "period_start")

    reg = pd.DataFrame(
        [
            {
                "period_start": t,
                "region_id": r,
                "region": name,
                "dno_region": name,
                "forecast": int(actual[i] + 10 * (r - 9)),
                "intensity_index": "moderate",
            }
            for i, t in enumerate(idx[::4])
            for r, name in REGIONS.items()
        ]
    ).astype({"forecast": "Int64"})
    write("regional_intensity", reg, "period_start")
    regmix = reg[["period_start", "region_id"]].merge(
        pd.DataFrame({"fuel": ["wind", "gas"]}), how="cross"
    )
    regmix["perc"] = 50.0
    write("regional_generation", regmix, "period_start")

    hours = pd.date_range(idx[0], idx[-1], freq="h")
    wx = pd.DataFrame(
        [
            {"time": h, "site": s, **{v: float(rng.uniform(0, 15)) for v in WEATHER_VARS}}
            for h in hours
            for s in WEATHER_SITES
        ]
    )
    write("weather_d1", wx, "time")

    issued = idx[-48].floor("D") + pd.Timedelta(hours=10)
    live_hours = pd.date_range(issued.floor("D"), periods=72, freq="h")
    live = pd.DataFrame(
        [
            {
                "issued_at": issued,
                "time": h,
                "site": s,
                **{v: float(rng.uniform(0, 15)) for v in WEATHER_VARS},
            }
            for h in live_hours
            for s in WEATHER_SITES
        ]
    )
    (root / "weather_live").mkdir(parents=True, exist_ok=True)
    live.to_parquet(root / "weather_live" / "fixture.parquet", index=False)
    snaps = pd.DataFrame(
        {
            "issued_at": issued,
            "period_start": pd.date_range(issued, periods=96, freq="30min"),
            "forecast": pd.array(rng.integers(100, 250, 96), dtype="Int64"),
        }
    )
    (root / "eso_forecast_snapshots").mkdir(parents=True, exist_ok=True)
    snaps.to_parquet(root / "eso_forecast_snapshots" / "fixture.parquet", index=False)
    print(f"fixture data written to {root}")


if __name__ == "__main__":
    main(Path(sys.argv[1] if len(sys.argv) > 1 else "data/fixture/raw"))
