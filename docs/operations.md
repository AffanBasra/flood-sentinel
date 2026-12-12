# Operations: idempotency, cost, run time, monitoring

## Is the weekly job incremental and idempotent?

Yes. Each layer only does new work, and re-running any step is safe.

| Layer | How it avoids reprocessing | Re-run safe? |
|---|---|---|
| Scrape (`ingest/scrape_idsr.py`) | `manifest.csv` lists every (year, week) already parsed. The runner starts empty, so `main.py weekly` first restores the manifest from S3. Only bulletins not in it are downloaded and parsed. | Yes. A second run finds 0 new weeks (tested: `test_run_on_fresh_runner_is_idempotent`). |
| Failed weeks | A failed download, or a bulletin that parses to 0 rows, is **not** written to the manifest, so the next run retries it (while it is among the latest 8). | Yes. |
| Upload (`ingest/upload_to_s3.py`) | `--skip-existing` compares a sha256 stored in S3 object metadata; unchanged files are skipped. `manifest.csv` and `parse_issues.csv` go last, and are held back if any data file failed, so S3 never claims a week is done before its files are there. | Yes. |
| Lake transform (`infra/lake_transform.py`) | Runs once per new or changed CSV (S3 event) and writes one Parquet file per week to a fixed key, so a re-run replaces that file instead of adding duplicates. | Yes. |
| Star schema and KPIs (`athena/02_marts.sql`, `03_kpi_views.sql`) | Views, computed on read over a few MB, so there is nothing to rebuild and they are never stale. | Yes. |

This is change data capture at file level: new bulletins in, nothing re-scraped. The model is views rather than tables, because the data is small.

**Known limits**
- `--latest 8`: if the job is broken for more than 8 weeks, older missed bulletins are not retried automatically. Run `python main.py scrape --years YYYY --weeks A B` once to backfill.
- `--force` re-parses and appends duplicate rows to `parse_issues.csv` (the review log only; no effect on data).
- GitHub can delay scheduled runs at busy times. The Sheets export runs at 09:17 UTC, four hours after the ingest; if the ingest is later than that, the dashboard shows that week's data the following Monday.

## Does it deploy to S3 correctly?

S3 is the storage layer, not where the code runs. The code runs on GitHub Actions (or anywhere the Docker image runs) and writes to `s3://$S3_BUCKET/raw/`:

```
raw/idsr/pdf/IDSR_<year>_W<week>.pdf
raw/idsr/csv/idsr_cases_<year>_w<week>.csv     <- converted to Parquet for Athena
raw/idsr/manifest.csv, raw/idsr/parse_issues.csv  <- job state
raw/idsr/runs/weekly_<timestamp>.json             <- run history (monitoring)
raw/pakdata/*.csv                                  <- one-off reference data
```

Checked by the tests against a fake S3 (moto): key layout, content type, sha256 metadata, skip-existing, manifest last, and state restore. What the tests cannot check, and must be checked once by hand: that the real bucket, IAM user and repo secrets exist and the policy in the README is attached. Run **Actions -> weekly-ingest -> Run workflow** once after setup; a green run with a `runs/*.json` file in S3 confirms it.

To run the job outside GitHub (e.g. on a schedule in AWS), use the image: `docker run --rm --env-file .env flood-sentinel weekly`.

## Cost

The repo is private, so GitHub Actions minutes come out of the account's monthly allowance: GitHub Free includes 2,000 Linux minutes a month (Pro 3,000). Past that, Linux 2-core runners cost $0.006 per minute (2026 price list). Each job is billed in whole minutes, rounded up.

| Workflow | When | Typical time | Minutes per month |
|---|---|---|---|
| weekly-ingest | Mondays | 2-4 min (install 1-2 min with pip cache; 1 new bulletin is about 10 s to download and parse) | about 10-20 |
| export-kpis-to-sheets | Mondays (skips in seconds if not configured) | 1-3 min | about 5-12 |
| ci (test + docker jobs, in parallel) | each push to a PR | about 2 + 3 min | about 5 per push; 20 pushes a month is about 100 |

Total: roughly 120-150 minutes a month, well inside the free 2,000. Expected GitHub cost: **$0**. Even with no free minutes left, it would be under $1 a month.

Other costs:
- **S3**: a few MB of PDFs per week; storage and requests are well under $0.10 a month.
- **AWS lake** (`infra/lake.yaml`: Lambda, EventBridge, Glue Catalog, Athena, CloudWatch, SNS): within free allowances at this size, under $0.05 a month in total. Breakdown in [`infra/README.md`](../infra/README.md).
- The one-off backfill (about 54 bulletins, about 10 minutes) is a manual run.

## Monitoring and logging

- **Logs**: every command logs with timestamps and levels (`--log-level DEBUG` for detail). GitHub keeps job logs for 90 days.
- **Run summary**: each weekly run writes JSON (status, duration, weeks found, rows per week, upload counts, problems, warnings) to `raw/idsr/runs/` in S3, as a run artifact, and as a table on the Actions job page.
- **Alerts**: the job exits non-zero, and GitHub emails whoever last edited the workflow's schedule, when:
  - a new bulletin parses to 0 rows (layout change),
  - an upload fails,
  - the newest bulletin is more than 8 weeks old. NIH publishes about 5 weeks behind (in December 2026 the newest was week 44 in week 49), so a longer gap means the site changed or the scraper broke. Tune with `--stale-weeks`. Backfill runs (`--years`/`--weeks`) skip this check.

**Backfill**: Actions -> weekly-ingest -> Run workflow, with `latest` 0, `years` `2024 2025` and `weeks` `22 48`. It restores the manifest first, so weeks already in S3 are skipped. It takes about 10-15 minutes, which is free within the Actions allowance.
- **Warnings only** (logged, job stays green): a bulletin link that fails to download, which is retried next week.
- **AWS lake**: a Lambda error raises a CloudWatch alarm that emails the address set in the stack (`infra/lake.yaml`).
