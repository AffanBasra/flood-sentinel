# Architecture

Python lands files in S3. Snowflake does all cleaning and modelling in SQL. Looker Studio reads the KPI views.

## 1. Ingest (Python, GitHub Actions)

| Script | Output | Why |
|---|---|---|
| `ingest/scrape_idsr.py` | `data/raw/idsr/pdf/*.pdf`, `data/raw/idsr/csv/idsr_cases_<year>_w<week>.csv`, `manifest.csv` | PDF table parsing is easier in Python (pdfplumber / PyMuPDF) than SQL. Keep PDFs so parsing can be re-run. |
| `ingest/load_pakdata.py` | `data/raw/pakdata/<name>.csv` | One-off export of the four reference datasets. |
| `ingest/upload_to_s3.py` | `s3://<bucket>/raw/<source>/...` | Same folder layout in S3; `--skip-existing` makes weekly runs cheap. |

Entry point: `main.py` (`python main.py <command>`), also the Docker image's entrypoint. The scheduled job is `python main.py weekly` (`ingest/weekly.py`): restore the manifest from S3, scrape new weeks, upload, run health checks, write a run summary. See `docs/operations.md`.

Schedule: `.github/workflows/weekly_ingest.yml`, Monday 05:17 UTC plus manual trigger. Credentials come from repo secrets.

## 2. S3 (raw zone)

```
s3://<bucket>/raw/idsr/pdf/IDSR_2025_W30.pdf
s3://<bucket>/raw/idsr/csv/idsr_cases_2025_w30.csv
s3://<bucket>/raw/idsr/manifest.csv
s3://<bucket>/raw/pakdata/pak_census_districts.csv   (and the other three)
```

PDFs and per-week CSVs are written once per bulletin (a re-parse overwrites the same key, and COPY reloads it because the ETag changes). `manifest.csv` and `parse_issues.csv` are restored from S3 at the start of each run and written back at the end, after every data file has uploaded (they are held back if any upload failed). Each weekly run also writes `raw/idsr/runs/weekly_<timestamp>.json`. S3 is the single source of truth for raw data.

## 3. Snowflake

| Schema | Built by | Contents | Why |
|---|---|---|---|
| `RAW` | `02`, `03` | Tables loaded by `COPY INTO ... MATCH_BY_COLUMN_NAME`, all `VARCHAR`, plus `_SOURCE_FILE`, `_LOADED_AT` | Loading never fails on bad types; full lineage. |
| `STAGING` | `04` | Views: typing (`TRY_TO_NUMBER`), province labels, district name mapping, disease aliases, ISO week fields, weekly weather, a pivoted wide table. Small seed tables for overrides. | Views are always fresh and cost nothing to store. Seed tables keep manual fixes in one place. |
| `ANALYTICS` | `05`, `06` | Star schema tables (rebuilt by `SP_BUILD_MARTS`) and KPI views | Fast, simple joins for BI. |

Access to S3 is through a storage integration (IAM role), so no AWS keys are stored in Snowflake.

Schedule: `07_tasks.sql`. `T_LOAD_RAW` (Mon 07:00 UTC) calls `RAW.SP_LOAD_RAW()`, then `T_BUILD_MARTS` calls `ANALYTICS.SP_BUILD_MARTS()`. COPY skips files already loaded, so reruns are safe.

## 4. BI

Looker Studio report on the `ANALYTICS.KPI_*` views (plus `V_RAIN_VS_CASES`). See `bi/README.md`.

## Data contracts

**IDSR CSV** (`raw/idsr/csv/idsr_cases_<year>_w<week>.csv`), header row, UTF-8, long format:

| Column | Type | Rule |
|---|---|---|
| `year` | int | 2024 or later |
| `epi_week` | int | 1 to 53, ISO week |
| `province` | text | as printed |
| `district` | text | as printed (mapped in `STAGING.DISTRICT_NAME_MAP`) |
| `disease` | text | as printed (mapped in `STAGING.DISEASE_ALIAS`) |
| `cases` | int | >= 0; no zero-filling of missing diseases |
| `source_pdf` | text | PDF file name |

**pakdata CSVs**: written as-is from the package (snake_case headers). RAW tables declare only the columns used; extra columns are ignored.

**Marts**: grain and keys in `docs/data_dictionary.md`. Keys: `WEEK_ID = year * 100 + iso_week`, `DISTRICT_ID = census district_code`, `DISEASE_ID` from `DIM_DISEASE`.

**Name standard**: Census 2023 district names. Every source maps to them. `STAGING.DISTRICT_NAME_UNMATCHED` must be empty for the 3 study provinces.
