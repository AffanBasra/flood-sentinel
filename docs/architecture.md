# Architecture

Python lands files in S3. An AWS lake turns each new CSV into Parquet, and all cleaning and modelling is SQL views in Athena. The five KPI views are copied to a Google Sheet each week, and a Looker Studio dashboard reads that Sheet.

![Architecture](architecture.svg)

Editable version of the diagram:

```mermaid
flowchart LR
  subgraph Sources
    NIH["NIH IDSR weekly bulletins (PDF)"]
    PAK["pakdata package<br/>census, weather, floods 2022, WDI"]
  end
  subgraph Ingest["Python ingest: main.py weekly (GitHub Actions, Mon 05:17 UTC)"]
    SCR["scrape_idsr.py<br/>PDF -> CSV, new weeks only"]
    LPD["load_pakdata.py<br/>-> CSV"]
    UP["upload_to_s3.py (boto3)"]
  end
  S3[("S3 raw/<br/>idsr/pdf, idsr/csv, pakdata")]
  subgraph Lake["AWS lake (infra/lake.yaml)"]
    LMB["Lambda<br/>CSV -> Parquet, checks"]
    ATH["Glue Catalog + Athena<br/>staging, star schema, KPI views"]
  end
  GS["Google Sheet<br/>(export_kpis_to_sheets.py, Mon 09:17 UTC)"]
  LS["Looker Studio dashboard"]

  NIH --> SCR --> UP
  PAK --> LPD --> UP
  UP --> S3 -->|EventBridge on new CSV| LMB --> ATH
  ATH --> GS --> LS
```

The AWS lake (`infra/`, CloudFormation) converts each new CSV to Parquet (IDSR partitioned by year and week) and makes it queryable in Athena, with an email alarm on failure. `athena/` holds the staging views, star schema and five KPI views; they deploy automatically when merged. Setup and cost: [`infra/README.md`](../infra/README.md).

## 1. Ingest (Python, GitHub Actions)

| Script | Output | Why |
|---|---|---|
| `ingest/scrape_idsr.py` | `data/raw/idsr/pdf/*.pdf`, `data/raw/idsr/csv/idsr_cases_<year>_w<week>.csv`, `manifest.csv` | PDF table parsing is easier in Python (PyMuPDF) than SQL. Keep PDFs so parsing can be re-run. |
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

PDFs and per-week CSVs are written once per bulletin (a re-parse overwrites the same key, and the Lambda rewrites that week's Parquet file). `manifest.csv` and `parse_issues.csv` are restored from S3 at the start of each run and written back at the end, after every data file has uploaded (they are held back if any upload failed). Each weekly run also writes `raw/idsr/runs/weekly_<timestamp>.json`. S3 is the single source of truth for raw data.

## 3. AWS lake and Athena

| Layer | Built by | Contents | Why |
|---|---|---|---|
| Curated Parquet | `infra/lake_transform.py` (Lambda) | `curated/idsr_cases/year=YYYY/epi_week=WW/`, plus the reference tables, all checked on the way in | Columnar and partitioned, so Athena scans only the weeks a query needs. |
| Staging views | `athena/01_staging.sql` | Typing (`try_cast`), province labels, district name mapping, disease aliases, ISO week fields, weekly weather. Seed data as views over `VALUES`. | Views are always fresh and cost nothing to store. Seed rows keep manual fixes in one place. |
| Star schema and KPI views | `athena/02_marts.sql`, `03_kpi_views.sql` | Dimensions, facts and the five KPI views, all as views | Data is a few MB, so computing on read costs fractions of a cent and is never stale. |

Deploy: the `athena-views` workflow runs `python main.py athena` whenever `athena/**` changes on `main`, and fails if a KPI view is empty.

## 4. BI

`bi/export_kpis_to_sheets.py` copies the five KPI views and `v_rain_vs_cases` to a Google Sheet every Monday (`export-kpis-to-sheets` workflow). Looker Studio reads the Sheet, because it has no free built-in Athena connector. See `bi/README.md`.

## Data contracts

**IDSR CSV** (`raw/idsr/csv/idsr_cases_<year>_w<week>.csv`), header row, UTF-8, long format:

| Column | Type | Rule |
|---|---|---|
| `year` | int | 2024 or later |
| `epi_week` | int | 1 to 53, ISO week |
| `province` | text | as printed |
| `district` | text | as printed (mapped in `district_name_map`) |
| `disease` | text | as printed (mapped in `disease_alias`) |
| `cases` | int | >= 0; no zero-filling of missing diseases |
| `source_pdf` | text | PDF file name |

**pakdata CSVs**: written as-is from the package (snake_case headers). The Lambda keeps only the columns the KPIs use, as text; extra columns are ignored.

**Marts**: grain and keys in `docs/data_dictionary.md`. Keys: `week_id = year * 100 + iso_week`, `district_id = census district_code`, `disease_id` from `dim_disease`.

**Name standard**: Census 2023 district names. Every source maps to them. `district_name_unmatched` must be empty for the 3 study provinces.
