PY := .venv/bin
DBT := $(PY)/dbt --project-dir dbt --profiles-dir dbt

.PHONY: install ingest build backtest predict export site all test lint docs

install:
	python3 -m venv .venv && $(PY)/pip install -e ".[dev]"

ingest:          ## pull raw data (incremental)
	$(PY)/gridcast snapshot
	$(PY)/gridcast ingest

build:           ## dbt models + data tests
	$(DBT) build

backtest:        ## rolling-origin evaluation of the day-ahead model
	$(PY)/gridcast backtest

predict:         ## forecast tomorrow
	$(PY)/gridcast predict

export:          ## dashboard JSON
	$(PY)/gridcast export

all: ingest build backtest predict export

site: export     ## serve the dashboard locally on :8000
	cd site && python3 -m http.server 8000

test:
	$(PY)/pytest -q

lint:
	$(PY)/ruff check . && $(PY)/ruff format --check .

docs:            ## dbt lineage docs on :8080
	$(DBT) docs generate && $(DBT) docs serve --port 8080
