"""Create the Athena KPI views and check they return rows.

Runs athena/01_staging.sql, 02_marts.sql and 03_kpi_views.sql statement by statement in
the flood_sentinel workgroup and database (infra/lake.yaml), stopping at the first
failure. Then counts the rows of each KPI view: an empty KPI view fails the run (exit 1),
so a broken join or missing reference data shows up here, not in the report. District
names with no census match are logged as a warning (add them to the override seed).
Every statement is CREATE OR REPLACE VIEW, so re-running is safe. Creating views scans
nothing; the checks scan a few MB.

Usage:
    python main.py athena      (AWS credentials with the athena policy in infra/lake.yaml)
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from pathlib import Path

import boto3
import pandas as pd
from dotenv import load_dotenv

log = logging.getLogger(__name__)

HERE = Path(__file__).resolve().parent
SQL_FILES = ("01_staging.sql", "02_marts.sql", "03_kpi_views.sql")
KPI_VIEWS = ("kpi_weekly_province", "kpi_district_change", "kpi_hotspots", "kpi_peak_week",
             "kpi_reporting_completeness")
DATABASE = WORKGROUP = "flood_sentinel"


def split_statements(sql: str) -> list[str]:
    """Split on ; outside string literals, dropping -- comments and empty statements."""
    out, buf, i, quoted = [], [], 0, False
    while i < len(sql):
        ch = sql[i]
        if quoted:
            buf.append(ch)
            if ch == "'":
                if sql[i + 1:i + 2] == "'":       # '' is an escaped quote
                    buf.append("'")
                    i += 1
                else:
                    quoted = False
        elif ch == "'":
            quoted = True
            buf.append(ch)
        elif sql.startswith("--", i):
            j = sql.find("\n", i)
            i = len(sql) if j < 0 else j
            continue
        elif ch == ";":
            out.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
        i += 1
    out.append("".join(buf))
    return [s.strip() for s in out if s.strip()]


def execute(athena, sql: str, poll: float = 1.0) -> str:
    """Run one statement in the workgroup and wait for it. Raises if it did not succeed."""
    qid = athena.start_query_execution(QueryString=sql, QueryExecutionContext={"Database": DATABASE},
                                       WorkGroup=WORKGROUP)["QueryExecutionId"]
    while True:
        status = athena.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if status["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(poll)
    if status["State"] != "SUCCEEDED":
        raise RuntimeError(f"{status['State']}: {status.get('StateChangeReason', '')}")
    return qid


def query(athena, sql: str) -> pd.DataFrame:
    """Run a SELECT and return all rows as text (Athena returns every value as a string)."""
    qid = execute(athena, sql)
    pages = athena.get_paginator("get_query_results").paginate(QueryExecutionId=qid)
    rows = [[c.get("VarCharValue") for c in r["Data"]] for p in pages for r in p["ResultSet"]["Rows"]]
    return pd.DataFrame(rows[1:], columns=rows[0])


def count(athena, view: str) -> int:
    return int(query(athena, f"SELECT count(*) AS n FROM {view}").iloc[0, 0])


def deploy(athena) -> int:
    for name in SQL_FILES:
        for stmt in split_statements((HERE / name).read_text(encoding="utf-8")):
            head = stmt.splitlines()[0]
            log.info("%s: %s", name, head)
            try:
                execute(athena, stmt)
            except RuntimeError as exc:
                raise RuntimeError(f"{name}: {head}: {exc}") from exc

    empty = []
    for view in KPI_VIEWS:
        n = count(athena, view)
        log.info("%s: %d rows", view, n)
        if n == 0:
            empty.append(view)
    unmatched = count(athena, "district_name_unmatched")
    if unmatched:
        log.warning("%d district name(s) have no census match; their cases are left out of the KPIs. "
                    "Add override rows (district_map.csv and both SQL folders):", unmatched)
        rows = query(athena, "SELECT source, province, district_raw, issue FROM district_name_unmatched")
        for row in rows.itertuples(index=False):
            log.warning("  %s", " | ".join(str(v) for v in row))
    if empty:
        log.error("empty KPI view(s): %s", ", ".join(empty))
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Create the Athena KPI views (athena/*.sql) and check they return rows.")
    ap.parse_args(argv)
    load_dotenv()
    return deploy(boto3.client("athena", region_name=os.getenv("AWS_REGION")))
