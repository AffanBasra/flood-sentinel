# flood-sentinel

Do Pakistan's monsoon floods drive waterborne and vector-borne disease? A repeatable pipeline that compares a flood year against a baseline year, district by district.

## Problem

Floods spread waterborne disease (diarrhoea, typhoid, cholera) through dirty water and vector-borne disease (malaria, dengue) through standing water. This project builds a small, repeatable data pipeline that compares weekly suspected cases in a **study (flood) year** against a **baseline year**, at district level, for Sindh, Khyber Pakhtunkhwa and Balochistan. It uses NIH Pakistan IDSR weekly bulletins for cases, the 2023 Census for population (to get rates per 100k), and ERA5 weather for rainfall, then reports where and when cases rose the most.

The years and week windows are one row of settings (`STAGING.STUDY_CONFIG`, see [Studying another year](#studying-another-year)). The default, and the case study below, is the **2025 monsoon floods against 2024**, ISO weeks 22 to 48. The weekly ingest keeps collecting every new bulletin, so later flood seasons can be studied without changing the code.

## Case study: the 2025 floods (EDA)

Full write-up: [`docs/eda.md`](docs/eda.md). Charts are rebuilt by `python main.py charts`.

Windows: the province ratios below use the peak flood weeks (ISO 33-40) and the pre-flood weeks (22-27). The district changes and the Snowflake KPI views use a wider monsoon window (28-40), so their ratios differ a little (for example KP malaria 1.23x instead of 1.26x).

- **KP shows the clearest flood signal.** In the flood weeks (ISO 33-40) KP had 1.26x the 2024 malaria rate and 1.46x the acute diarrhoea rate per reporting district. Diarrhoea was already 1.26x before the floods (weeks 22-27), so against that pre-flood gap malaria was about 39% above expected and diarrhoea about 16%.
- **Sindh's malaria rose late, along the Indus.** Province-wide the flood weeks look normal, but weeks 41-48 are 1.23x. District rises sit on the flood path: Hyderabad +168%, Ghotki +94%, Matiari +74%, Sanghar +46%.
- **The worst-hit district looks flat.** Buner (KP) shows no rise, which may point to damaged facilities or care given outside IDSR, not to no disease.
- **Rain was unequal.** Late June to mid September 2025 rain was 1.7x 2024 in Lahore and 1.3x in Peshawar, but 0.4x in Sukkur and Quetta. Sindh's floods came down the rivers.

![Weekly cases per reporting district, 2025 vs 2024](eda/charts/01_weekly_by_province.png)

| Malaria: district change | Acute diarrhoea: district change |
|---|---|
| ![Malaria change by district](eda/charts/03_district_change_malaria.png) | ![Diarrhoea change by district](eda/charts/02_district_change_diarrhoea.png) |

| Rain by city | Reporting completeness |
|---|---|
| ![Rainfall by city](eda/charts/04_rainfall_by_city.png) | ![Districts reporting per week](eda/charts/05_reporting_completeness.png) |

## Architecture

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
  subgraph Snowflake["Snowflake (Tasks, Mon 07:00 UTC)"]
    RAW["RAW<br/>COPY INTO, all VARCHAR"]
    STG["STAGING<br/>typed views, name mapping,<br/>ISO weeks, pivot"]
    MART["ANALYTICS<br/>star schema + KPI views"]
  end
  subgraph Lake["AWS lake (infra/lake.yaml)"]
    LMB["Lambda<br/>CSV -> Parquet, checks"]
    ATH["Glue Catalog + Athena<br/>staging, star schema, KPI views"]
  end
  LS["Looker Studio report"]
  GS["Google Sheet<br/>(backup source, survives trial end)"]

  NIH --> SCR --> UP
  PAK --> LPD --> UP
  UP --> S3 -->|storage integration + external stage| RAW --> STG --> MART --> LS
  MART -->|export_kpis_to_sheets.py| GS --> LS
  S3 -->|EventBridge on new CSV| LMB --> ATH
  ATH -->|export_kpis_to_sheets.py| GS
```

Next to Snowflake, an AWS-native query layer (`infra/`, CloudFormation) converts each new CSV to Parquet (IDSR partitioned by year and week) and makes it queryable in Athena, with an email alarm on failure. `athena/` holds the same staging, star schema and five KPI views as Snowflake, in Athena SQL; they deploy automatically when merged, and the Google Sheet export reads them by default. Setup and cost: [`infra/README.md`](infra/README.md).

## Folder map

```
main.py               entry point: python main.py <pakdata|scrape|upload|weekly|charts|sheets>
Dockerfile            one image for every command (ENTRYPOINT python main.py)
.github/workflows/ci.yml             tests + Docker build on every pull request
.github/workflows/weekly_ingest.yml  weekly scrape + upload to S3 (Mon 05:17 UTC)
.github/workflows/export_sheets.yml  optional: KPI views (Athena or Snowflake) -> Google Sheet (Mon 09:17 UTC)
.github/workflows/reference_data.yml by hand: pakdata reference CSVs -> S3 raw/pakdata/
.github/workflows/athena_views.yml   on merge of athena/**: create the Athena views, check KPIs
ingest/
  weekly.py           the scheduled job: restore state, scrape, upload, health checks, run summary
  scrape_idsr.py      download IDSR PDFs, parse district tables to long CSV (incremental, manifest)
  load_pakdata.py     export pakdata datasets to CSV
  upload_to_s3.py     upload a folder to s3://$S3_BUCKET/raw/<source>/ (manifest last)
athena/
  01_staging.sql      study settings, seed data and cleaning views (mirrors snowflake/04)
  02_marts.sql        star schema as views (mirrors snowflake/05)
  03_kpi_views.sql    the five KPI views, same columns as Snowflake (mirrors snowflake/06)
  run.py              python main.py athena: create the views in order, check the KPIs have rows
infra/
  lake.yaml           CloudFormation: Lambda, EventBridge rule, Glue table, Athena workgroup, alarm
  lake_transform.py   the Lambda: raw IDSR and pakdata CSVs -> curated Parquet
tests/                pytest suite (S3 faked with moto, no network or credentials needed)
snowflake/
  01_setup.sql        warehouse, database, schemas, storage integration, stage
  02_raw_tables.sql   RAW landing tables
  03_load.sql         COPY INTO procedure
  04_staging.sql      study settings (STUDY_CONFIG), cleaning views, name mapping, seed tables
  05_marts.sql        star schema build procedure
  06_kpi_views.sql    KPI views for BI
  07_tasks.sql        weekly task chain
bi/
  README.md                  Looker Studio report plan
  export_kpis_to_sheets.py   copy KPI views to a Google Sheet (backup data source)
eda/
  make_charts.py      EDA charts from eda/data/*.csv
  charts/             PNG charts used in this README
data/reference/district_map.csv   raw IDSR district names -> standard -> census 2023 name
docs/                 architecture, KPIs, data dictionary, operations (cost, monitoring), plan
data/raw/             local downloads (git-ignored)
```

## Setup

1. Python 3.11, then `pip install -r requirements.txt` (or `make install`; add `-dev` for the tests).
2. `cp .env.example .env` and fill in AWS and Snowflake values.
3. Create an S3 bucket and an IAM role Snowflake can assume (read access on `raw/`).
4. One-off loads: `python main.py pakdata`, then `python main.py scrape --years 2024 2025 --weeks 22 48` (the study window, about 10 minutes), then `python main.py upload --src data/raw/pakdata --source pakdata` and `python main.py upload --src data/raw/idsr --source idsr --skip-existing`. The `make pakdata`, `make backfill` and `make upload` targets run the same commands.
5. In Snowflake run `snowflake/01_setup.sql` to `07_tasks.sql` in order. After `01`, put the integration's IAM user ARN and external ID into the IAM role trust policy.
6. Check `STAGING.DISTRICT_NAME_UNMATCHED` is empty; add rows to `STAGING.DISTRICT_NAME_OVERRIDE` if not.
7. Add repo secrets `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_REGION`, `S3_BUCKET` for the GitHub Action. Give that IAM user only what it needs (or use GitHub OIDC with a role, which avoids long-lived keys):

   ```json
   {"Version": "2012-10-17", "Statement": [
     {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject"],
      "Resource": "arn:aws:s3:::<bucket>/raw/*"},
     {"Effect": "Allow", "Action": "s3:ListBucket", "Resource": "arn:aws:s3:::<bucket>",
      "Condition": {"StringLike": {"s3:prefix": ["raw/*"]}}}]}
   ```

   The Snowflake role needs only `s3:GetObject`, `s3:GetObjectVersion` and `s3:ListBucket` on `raw/`.
8. Connect Looker Studio to the `ANALYTICS` views (see `bi/README.md`). Backup: run `python main.py sheets` and point Looker Studio at the Google Sheet, which keeps working after the Snowflake trial ends.

## Running

Everything goes through one entry point; `python main.py <command> --help` shows each command's options.

| Command | What it does |
|---|---|
| `python main.py weekly` | The scheduled job: restore the manifest from S3, scrape new bulletins, upload, health checks, run summary |
| `python main.py scrape [--latest N] [--years ...] [--weeks FROM TO] [--force]` | Download and parse bulletins; weeks already in the manifest are skipped |
| `python main.py upload --src DIR --source NAME [--skip-existing]` | Upload a folder to `s3://$S3_BUCKET/raw/NAME/` |
| `python main.py pakdata` | Export the pakdata reference datasets to CSV |
| `python main.py charts` | Rebuild the EDA charts |
| `python main.py athena` | Create the Athena KPI views (`athena/*.sql`) and check each one has rows |
| `python main.py sheets` | Copy the KPI views to a Google Sheet (`KPI_SOURCE=athena`, the default, or `snowflake`) |

`--log-level DEBUG` (before the command) or `LOG_LEVEL=DEBUG` gives more detail.

Docker runs the same commands: `docker build -t flood-sentinel .` then `docker run --rm --env-file .env flood-sentinel weekly`.

## Studying another year

The ingest is not tied to a year: the weekly job keeps adding every new bulletin. To compare a new flood season:

1. Backfill any weeks you do not have yet, e.g. `make backfill YEARS="2025 2026"`, then upload.
2. In Snowflake, edit `STAGING.STUDY_CONFIG` in `snowflake/04_staging.sql` (baseline year, study year, week windows, flood reference week), re-run the file, then `CALL ANALYTICS.SP_BUILD_MARTS();`.
3. Add any new bulletin gaps to `STAGING.WEEK_DATA_NOTE`, and review the hotspot thresholds in `DIM_DISEASE` (they were set on the 2024 baseline).

KPI columns are named `*_BASELINE` / `*_STUDY`, so dashboards keep working; `BASELINE_YEAR` and `STUDY_YEAR` columns say which years they are.

## Tests and CI

`python -m pytest` (after `pip install -r requirements-dev.txt`). The suite needs no network or credentials: S3 is faked with moto, the NIH site is faked, and parser tests use a generated bulletin PDF. Snowflake SQL is checked statically (study years come from config, KPI names match the export, name maps agree); run the SQL in Snowflake to test it fully.

`.github/workflows/ci.yml` runs the tests, lints the CloudFormation template (`cfn-lint`) and builds the Docker image on every pull request. Changes reach `main` only through reviewed pull requests with green checks.

Dependabot (`.github/dependabot.yml`) checks GitHub Actions versions and the pip requirements monthly, and opens at most one grouped update PR per ecosystem.

## Monitoring

The weekly job fails, and GitHub emails the workflow owner, when a new bulletin parses to 0 rows (layout change), an upload fails, or the newest bulletin is more than 8 weeks old (NIH runs about 5 weeks behind, so longer means the site or scraper broke). Each run writes a summary to the Actions job page and a JSON record to `s3://$S3_BUCKET/raw/idsr/runs/`. Cost, run time and idempotency are covered in [`docs/operations.md`](docs/operations.md).

## Data sources

| Source | What we use | Link |
|---|---|---|
| NIH Pakistan IDSR weekly bulletin | Suspected cases by district, week, disease | https://www.nih.org.pk/phb/weekly-bulletin |
| pakdata (Python package) | `pak_census_districts`, `pak_weather`, `pak_floods_2022`, `pak_economy` | https://github.com/junaidaslam2006/pakData |
| World Bank WDI (via pakdata `pak_economy`) | National context indicators | https://databank.worldbank.org/source/world-development-indicators |

Diseases: `malaria`, `acute_diarrhoea` (AD non-cholera), `bloody_diarrhoea`, `typhoid`, `cholera_awd`, `dengue`.

## Data caveats

- IDSR counts are **suspected** cases, not lab-confirmed.
- **Punjab does not report** to NIH IDSR, so it is out of scope.
- **2025 week 46 is missing** (broken link on the NIH site). 2024 week 47 has an unusual table layout; the current scraper rebuilds it from word positions, but the EDA charts leave it out. Both are flagged in `DIM_WEEK.DATA_NOTE`.
- **Dengue and cholera/AWD are only partly reported**: each province table lists only that week's top 10 diseases, so a missing row means "not in top 10", not zero.
- **Reporting completeness varies**: Balochistan reports 18 to 35 districts per week. Compare **per-reporting-district rates**, not raw totals.
- Weather is **city level** (16 cities in pakdata). Each district is linked to its own or nearest city, so rainfall is approximate for rural districts.
- Census population is 2023; it is used as the denominator for every year.

## Licence

Code: [MIT](LICENSE). Data keeps its source licence: pakdata weather (Open-Meteo / ERA5) and `pak_economy` (World Bank WDI) are CC BY 4.0; the census is PBS open data (attribution); `pak_floods_2022` (UNOSAT via HDX) is **CC BY-SA 4.0**, so any shared copy or derivative of that file must keep the same licence. Credit NIH Pakistan for IDSR data. Raw data files are not committed to this repo.
