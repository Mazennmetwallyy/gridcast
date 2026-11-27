"""Command line entry point: ``gridcast <command>``."""

from __future__ import annotations

import argparse
import logging
from datetime import datetime, timezone


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(prog="gridcast")
    sub = p.add_subparsers(dest="cmd", required=True)
    ing = sub.add_parser("ingest", help="pull raw data into data/raw")
    ing.add_argument("--only", choices=["national", "regional", "weather"], action="append")
    ing.add_argument("--full", action="store_true", help="re-pull every month")
    sub.add_parser("snapshot", help="archive the live ESO + weather forecasts")
    sub.add_parser("backtest", help="train and evaluate the day-ahead model")
    sub.add_parser("predict", help="forecast tomorrow from the latest snapshot")
    sub.add_parser("export", help="write dashboard JSON to site/data")
    args = p.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    now = datetime.now(timezone.utc)

    if args.cmd == "ingest":
        from gridcast.ingest import LOADERS

        for name in args.only or list(LOADERS):
            LOADERS[name](now.date(), args.full)
    elif args.cmd == "snapshot":
        from gridcast.ingest import snapshot_live

        snapshot_live(now)
    elif args.cmd == "backtest":
        from gridcast.model import run_backtest

        run_backtest()
    elif args.cmd == "predict":
        from gridcast.model import predict_latest

        predict_latest()
    elif args.cmd == "export":
        from gridcast.export import export_site

        export_site()


if __name__ == "__main__":
    main()
