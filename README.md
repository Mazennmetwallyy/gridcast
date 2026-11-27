# Gridcast

[![ci](https://github.com/Mazennmetwallyy/gridcast/actions/workflows/ci.yml/badge.svg)](https://github.com/Mazennmetwallyy/gridcast/actions/workflows/ci.yml)
[![daily](https://github.com/Mazennmetwallyy/gridcast/actions/workflows/daily.yml/badge.svg)](https://github.com/Mazennmetwallyy/gridcast/actions/workflows/daily.yml)

**How clean is Great Britain's electricity, and when will it be cleanest tomorrow?**

Gridcast is an end-to-end data pipeline over the National Energy System Operator's
Carbon Intensity API. It pulls every national and regional half-hour since January 2023,
models the data in a tested dbt + DuckDB warehouse, forecasts tomorrow's carbon intensity
from weather forecasts, and publishes a static dashboard that GitHub Actions rebuilds every day.

**Live dashboard: https://mazennmetwallyy.github.io/gridcast/**

![Dashboard](docs/dashboard.png)

## Results

### Day-ahead forecast (rolling-origin backtest, January to November 2026)

Each forecast is issued at 10:00 UTC for all 48 half-hours of the next day (14 to 38 hours
ahead). Every test month uses a model retrained only on data available before that month.
There are 15,840 test half-hours.

| Method | MAE (gCO₂/kWh) | RMSE | Picks a 3-hour window within 5 g of the best |
|---|---:|---:|---:|
| **Gridcast model** | **22.4** | **29.2** | **72% of days** |
| Same time, latest known day (persistence) | 43.2 | 55.9 | 49% |
| Same time last week | 53.3 | 66.5 | 54% |
| ESO final forecast (near real time, reference only) | 9.9 | 14.4 | 85% |

- Overall the model's error is **48% lower than persistence**, and it beats persistence in every
  one of the 11 test months.
- Choosing a charging window from the model's forecast lands, on average, 6.3 g/kWh above
  the best window in hindsight, against 15.2 g/kWh for persistence.
- The ESO's archived forecast is the one made shortly before each half-hour, not a day
  ahead. It is shown as a reference rather than a like-for-like competitor. The daily job
  now archives the ESO's 48-hour forecast every day, so a fair day-ahead comparison builds
  up over time (`mart_eso_dayahead_accuracy`).
- Most useful features, by permutation importance: offshore wind speed, a clipped
  wind-power proxy (speed³), the day's mean wind power, then time of day and day of week.

### What the warehouse shows

| | 2023 | 2024 | 2025 | 2026 (to 27 Nov) |
|---|---:|---:|---:|---:|
| Average intensity (gCO₂/kWh) | 152.4 | 125.2 | 129.2 | 126.1 |
| Wind + solar + hydro share | 35.9% | 37.5% | 38.4% | 40.3% |

- Coal last supplied 1% or more of generation on 28 September 2024, two days before
  Britain's last coal plant (Ratcliffe-on-Soar) closed.
- In South East England, charging an electric car (21 kWh) in each day's cleanest 3-hour
  window instead of its dirtiest would have saved 2.4 kg of CO₂ a day on average over the
  last year (`mart_home_greenest_window`).

## How it works

```mermaid
flowchart LR
    A[Carbon Intensity API<br/>national, regional, mix] --> I[gridcast ingest<br/>monthly Parquet, idempotent]
    W[Open-Meteo<br/>archived weather forecasts] --> I
    L[Live ESO 48h forecast<br/>+ live weather] --> S[gridcast snapshot<br/>append-only archive]
    I --> D[(dbt + DuckDB<br/>staging, intermediate, marts<br/>55 data tests)]
    S --> D
    D --> M[gridcast backtest / predict<br/>gradient-boosted trees]
    D --> E[gridcast export<br/>JSON]
    M --> E
    E --> P[Static dashboard<br/>GitHub Pages]
```

| Layer | What it does |
|---|---|
| `src/gridcast/ingest.py` | Pulls the APIs in date windows that respect their limits (30 days national, 14 regional) and writes one Parquet file per month. Finished months are cached and recent months are always re-pulled, because the API back-fills actuals. |
| `dbt/models/staging` | Types and renames the raw Parquet. Tests cover uniqueness of each half-hour, value ranges and accepted index values. |
| `dbt/models/intermediate` | Pivots the generation mix to one row per half-hour and turns 10 weather sites into grid features: offshore wind, Scottish wind, a wind-power proxy, solar radiation and temperature. Historical and live weather share one macro, so backtest and live features are identical. |
| `dbt/models/marts` | `fct_national_halfhour`, `fct_regional_halfhour` (957k rows), `dim_region`, plus daily and monthly trends, the ESO's forecast error by hour, regional hour-of-day profiles and the home region's greenest window. |
| `src/gridcast/model.py` | Feature building with an explicit issue time, the rolling-origin backtest, live prediction and the live track record. |
| `site/` | Static HTML/JS dashboard built with Observable Plot. No server. |
| `.github/workflows/daily.yml` | Runs at 10:00 UTC: snapshot, ingest, `dbt build`, backtest, predict, export, then deploys to Pages. Raw data persists between runs as a release asset. |

### Avoiding leakage

A day-ahead forecast is only honest if it uses nothing that was unknown at issue time:

- **Actuals.** Lags stop one hour before the issue time. A unit test overwrites every
  value after the cut-off and checks that the features do not change.
- **Weather.** Training uses archived *forecasts*, not observed weather. It uses runs
  initialised two days before each hour (Open-Meteo's `previous_day2`). A first version used
  one-day-old runs. For targets more than 24 hours ahead, those runs could have been made
  *after* the 10:00 issue time. Switching to two-day-old runs fixed that. Test MAE moved from
  21.3 to 22.4, and the higher figure is the one reported.
- **Retraining.** Each test month's model only sees rows whose actuals were published
  before that month's first forecast.

### Data quality findings

The dbt tests caught real issues in the source data. They are recorded as warnings, not
hidden:

- 43 half-hours in January and August 2025 have an actual value but no forecast.
- October 2023 is missing 6% of its half-hours. The API returns gaps, so the pipeline
  reindexes to a full 30-minute grid and leaves the gaps as nulls instead of
  interpolating.
- A few 2026 half-hours report 0.1–0.4% coal after the last coal plant closed, so "last
  coal" uses a 1% threshold.

## Run it locally

```bash
make install          # venv + dependencies (Python 3.10+)
make ingest           # ~10 minutes for the first full backfill, seconds after that
make build            # dbt build: models + 55 tests
make backtest         # ~1 minute
make predict export
make site             # http://localhost:8000
make docs             # dbt lineage graph at http://localhost:8080
make test lint
```

CI runs without network access to the data APIs. `scripts/make_fixture_data.py` writes a
synthetic dataset with the same schemas, and CI runs the whole dbt build, a live prediction
and the dashboard export against it.

## Limitations

- "Actual" intensity is itself the ESO's estimate from metered generation, not a direct
  measurement.
- Regional values exist only as ESO forecasts. There are no regional actuals to score against.
- The live forecast uses the latest weather run at issue time, which is fresher than the
  two-day-old runs used in the backtest. Live accuracy is expected to be similar or a little
  better, but the live track record on the dashboard is the number to trust.
- Open-Meteo's archived forecasts start in February 2024, so the model trains on about
  two years of data.

## Data

- [Carbon Intensity API](https://carbonintensity.org.uk), National Energy System Operator, CC BY 4.0.
- [Open-Meteo](https://open-meteo.com) Previous Runs and Forecast APIs, CC BY 4.0.
