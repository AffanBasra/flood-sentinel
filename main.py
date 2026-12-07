"""Flood Sentinel entry point.

    python main.py <command> [command options]
    python main.py <command> --help

Commands:
    pakdata   export the pakdata reference datasets to CSV        (ingest/load_pakdata.py)
    scrape    download + parse IDSR bulletins to CSV               (ingest/scrape_idsr.py)
    upload    upload a local folder to s3://$S3_BUCKET/raw/<source> (ingest/upload_to_s3.py)
    weekly    the scheduled job: restore, scrape, upload, monitor  (ingest/weekly.py)
    charts    rebuild the EDA charts in eda/charts/                (eda/make_charts.py)
    athena    create the Athena KPI views and check they have rows (athena/run.py)
    sheets    copy the KPI views (Athena or Snowflake) to a Sheet  (bi/export_kpis_to_sheets.py)

Run from the repo root: default paths (data/raw/..., eda/...) are relative to it.
Log level: --log-level or the LOG_LEVEL env var (default INFO).
"""
from __future__ import annotations

import argparse
import logging
import os
import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


# Imports happen inside each command, so `main.py scrape` does not load Snowflake,
# gspread or matplotlib.
def _pakdata(argv):
    from ingest import load_pakdata
    return load_pakdata.main(argv)


def _scrape(argv):
    from ingest import scrape_idsr
    return scrape_idsr.main(argv)


def _upload(argv):
    from ingest import upload_to_s3
    return upload_to_s3.main(argv)


def _weekly(argv):
    from ingest import weekly
    return weekly.main(argv)


def _athena(argv):
    from athena import run
    return run.main(argv)


def _no_options(command, description, argv):
    """Commands without options still answer --help and reject unknown flags,
    so `sheets --help` never runs the export."""
    argparse.ArgumentParser(prog=f"main.py {command}", description=description).parse_args(argv)


def _charts(argv):
    _no_options("charts", "Rebuild the EDA charts in eda/charts/ from eda/data/.", argv)
    runpy.run_path(str(ROOT / "eda" / "make_charts.py"), run_name="__main__")
    return 0


def _sheets(argv):
    _no_options("sheets", "Copy the KPI views to a Google Sheet. KPI_SOURCE=athena (default) needs "
                          "AWS settings, KPI_SOURCE=snowflake needs SNOWFLAKE_*; both need GOOGLE_*.", argv)
    from bi import export_kpis_to_sheets
    return export_kpis_to_sheets.main()


COMMANDS = {"pakdata": _pakdata, "scrape": _scrape, "upload": _upload,
            "weekly": _weekly, "athena": _athena, "charts": _charts, "sheets": _sheets}


def setup_logging(level: str) -> None:
    logging.basicConfig(level=level.upper(), force=True,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="main.py", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--log-level", default=os.getenv("LOG_LEVEL", "INFO"),
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"], type=str.upper)
    parser.add_argument("command", choices=COMMANDS)
    parser.add_argument("args", nargs=argparse.REMAINDER, help="options for the command")
    a = parser.parse_args(argv)
    setup_logging(a.log_level)
    return COMMANDS[a.command](a.args) or 0


if __name__ == "__main__":
    sys.exit(main())
