"""The scheduled weekly job: scrape new IDSR bulletins to S3 and report on the run.

Restores state from S3, scrapes new bulletins, uploads them, checks the run's health
and writes a run summary.

Steps:
    1. Restore manifest.csv and parse_issues.csv from S3 (the runner starts empty).
       "Not found" means first run; any other error stops the job, because carrying on
       without the manifest would re-scrape and then overwrite it with a shorter one.
    2. Scrape the latest N bulletins; weeks already in the manifest are skipped.
    3. Upload new files (sha256 skip-existing; state files last, see upload_to_s3.py).
    4. Health checks. Problems fail the job (exit 1), so GitHub emails the owner:
         - a new bulletin parsed to 0 rows (layout change)
         - an upload failed
         - the newest bulletin is more than --stale-weeks old (default 8; NIH runs about
           5 weeks behind, so more than that means the site or the scraper broke)
       Warnings (e.g. a bulletin link that 404s) are logged but do not fail the job.
    5. Run summary: JSON in <out>/runs/ and s3://<bucket>/raw/idsr/runs/, plus a
       markdown table in the GitHub Actions job summary when GITHUB_STEP_SUMMARY is set.

Usage:
    python main.py weekly [--out data/raw/idsr] [--latest 8] [--stale-weeks 8]
    python main.py weekly --latest 0 --years 2024 2025 --weeks 22 48     (one-off backfill)
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import boto3
from botocore.exceptions import BotoCoreError, ClientError
from dotenv import load_dotenv

from ingest import scrape_idsr, upload_to_s3

log = logging.getLogger(__name__)

S3_PREFIX = "raw/idsr"


def restore_state(s3, bucket: str, out, prefix: str = S3_PREFIX) -> list[str]:
    """Download the state files that exist in S3. Returns the names restored.

    Existence is checked with a list call rather than by catching a 404: with the
    README's IAM policy (ListBucket limited to raw/*) a missing key can come back as
    403, which would look like an access error. Any error here stops the run."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    restored = []
    for name in upload_to_s3.STATE_FILES:
        key = f"{prefix}/{name}"
        listed = s3.list_objects_v2(Bucket=bucket, Prefix=key).get("Contents", [])
        if not any(o["Key"] == key for o in listed):
            log.info("no %s in S3 yet (first run)", name)
            continue
        s3.download_file(bucket, key, str(out / name))
        restored.append(name)
    log.info("restored from S3: %s", ", ".join(restored) or "nothing")
    return restored


def weeks_behind(latest_week: str, today: date) -> int:
    """Whole weeks between the start of week 'YYYY-Www' and today. Computed like the
    week start in athena/01_staging.sql (from the Monday of the week holding 4 January),
    so a bulletin numbered week 53 in a 52-week year still works."""
    year, week = (int(x) for x in latest_week.split("-W"))
    jan4 = date(year, 1, 4)
    start = jan4 - timedelta(days=jan4.isoweekday() - 1) + timedelta(weeks=week - 1)
    return (today - start).days // 7


def check_health(scraped: dict, uploaded: dict, today: date, stale_weeks: int | None = 8) -> tuple[list, list]:
    """Problems fail the run; warnings do not. stale_weeks=None skips the staleness check
    (backfills fetch old weeks on purpose)."""
    problems, warnings = [], []
    for w in scraped["weeks"]:
        label = f"{w['year']}-W{w['week']:02d}"
        if w["status"] == "empty":
            problems.append(f"{label}: bulletin parsed to 0 rows (layout change?)")
        elif w["status"] == "download_failed":
            warnings.append(f"{label}: download failed, will retry next run")
    if uploaded["failed"]:
        problems.append(f"{uploaded['failed']} upload(s) failed; manifest not updated in S3")
    latest = scraped.get("latest_week")
    if latest is None:
        problems.append("no bulletins in the manifest")
    elif stale_weeks is not None and weeks_behind(latest, today) > stale_weeks:
        problems.append(f"data is stale: newest bulletin is {latest}, "
                        f"{weeks_behind(latest, today)} weeks ago (limit {stale_weeks})")
    return problems, warnings


def step_summary(summary: dict) -> str:
    sc, up = summary["scrape"], summary["upload"]
    lines = [f"## Weekly ingest: {summary['status'].upper()}", "",
             f"Duration {summary['duration_s']} s. Newest bulletin: {sc['latest_week']}. "
             f"Weeks in manifest: {sc['manifest_weeks']}.", "",
             f"Bulletins listed {sc['listed']}, selected {sc['selected']}, new {sc['new']}. "
             f"Upload: {up['uploaded']} uploaded, {up['skipped']} skipped, {up['failed']} failed.", ""]
    if sc["weeks"]:
        lines += ["| Week | Status | Rows | Issues |", "|---|---|---|---|"]
        lines += [f"| {w['year']}-W{w['week']:02d} | {w['status']} | {w['rows']} | {w['issues']} |"
                  for w in sc["weeks"]]
        lines.append("")
    lines += [f"- :x: {p}" for p in summary["problems"]]
    lines += [f"- :warning: {w}" for w in summary["warnings"]]
    return "\n".join(lines) + "\n"


def run(out="data/raw/idsr", latest: int = 8, stale_weeks: int = 8, today: date | None = None,
        bucket: str | None = None, s3=None, years=None, weeks=None) -> int:
    started = time.monotonic()
    started_at = datetime.now(timezone.utc)
    bucket = bucket or os.environ["S3_BUCKET"]
    s3 = s3 or boto3.client("s3", region_name=os.getenv("AWS_REGION"))
    out = Path(out)

    restore_state(s3, bucket, out)
    scraped = scrape_idsr.scrape(out, years=years, weeks=weeks, latest=latest)
    uploaded = upload_to_s3.upload_folder(out, bucket, "idsr", skip_existing=True, s3=s3)
    backfill = bool(years or weeks)
    problems, warnings = check_health(scraped, uploaded, today or date.today(),
                                      None if backfill else stale_weeks)

    summary = {"status": "failed" if problems else "ok",
               "started_at": started_at.isoformat(timespec="seconds"),
               "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "duration_s": round(time.monotonic() - started, 1),
               "scrape": scraped, "upload": uploaded, "problems": problems, "warnings": warnings}
    runs = out / "runs"
    runs.mkdir(exist_ok=True)
    path = runs / f"weekly_{started_at:%Y%m%dT%H%M%SZ}.json"
    path.write_text(json.dumps(summary, indent=2))
    try:
        s3.upload_file(str(path), bucket, f"{S3_PREFIX}/runs/{path.name}",
                       ExtraArgs={"ContentType": "application/json",
                                  "Metadata": {"sha256": upload_to_s3.sha256(path)}})
    except (BotoCoreError, ClientError) as exc:
        problems.append(f"could not upload run summary to S3: {exc}")
        summary["status"] = "failed"

    for w in warnings:
        log.warning(w)
    for p in problems:
        log.error(p)
    log.info("run summary: %s", json.dumps({k: summary[k] for k in ("status", "duration_s", "problems")}))
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(step_summary(summary))
    return 1 if problems else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default="data/raw/idsr")
    ap.add_argument("--latest", type=int, default=8,
                    help="look at the N newest bulletins (default 8; 0 = no limit, for backfills)")
    ap.add_argument("--years", type=int, nargs="*", default=None, help="backfill: only these years")
    ap.add_argument("--weeks", type=int, nargs=2, default=None, metavar=("FROM", "TO"),
                    help="backfill: only these ISO weeks")
    ap.add_argument("--stale-weeks", type=int, default=8,
                    help="fail if the newest bulletin is older than this many weeks (default 8; "
                         "NIH publishes about 5 weeks behind)")
    a = ap.parse_args(argv)
    load_dotenv()
    if not os.getenv("S3_BUCKET"):
        log.error("S3_BUCKET is not set (check .env or repo secrets)")
        return 1
    return run(a.out, latest=a.latest, stale_weeks=a.stale_weeks, years=a.years, weeks=a.weeks)
