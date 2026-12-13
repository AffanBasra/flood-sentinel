# Flood Sentinel

[![CI](https://github.com/AffanBasra/flood-sentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/AffanBasra/flood-sentinel/actions/workflows/ci.yml)
![Python 3.11](https://img.shields.io/badge/python-3.11-3776AB)
![AWS](https://img.shields.io/badge/AWS-S3%20·%20Lambda%20·%20Glue%20·%20Athena-FF9900)
![IaC](https://img.shields.io/badge/IaC-CloudFormation-E7157B)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

**Do Pakistan's monsoon floods bring disease outbreaks, and where?**

Pakistan's National Institute of Health publishes disease counts as weekly PDF bulletins. They cover nearly 100 districts, but nobody can query them. Flood Sentinel turns them into an analytics-ready dataset, automatically, every week. It compares each district's flood-season disease rates (malaria, diarrhoea, typhoid, cholera, dengue) against a baseline year and shows where cases rose the most.

- **Automated:** a scheduled job finds new bulletins, parses their tables and lands them in S3. Nobody downloads a PDF by hand.
- **Serverless lake:** each new file becomes partitioned Parquet that Athena can query within seconds. CloudFormation defines it all, and it costs close to nothing.
- **Tested and monitored:** 100+ tests, data contracts checked in CI, health checks on every run, and an email alert when something breaks.

![Architecture](docs/architecture.svg)

## What the data shows: the 2025 floods against 2024

- **Khyber Pakhtunkhwa shows the clearest flood signal.** In the flood weeks, malaria per reporting district was 1.26x the 2024 rate and acute diarrhoea 1.46x. Diarrhoea was already 1.26x before the floods, so against that gap malaria ran about 39% above expected.
- **Sindh's malaria rose late, along the Indus.** District rises follow the flood path: Hyderabad +168%, Ghotki +94%, Matiari +74%.
- **The worst-hit district looks flat.** Buner shows no rise. Damaged health facilities may have stopped reporting, so a flat line here does not mean no disease.
- **The rain was uneven.** Rainfall was 1.7x 2024 in Lahore, but 0.4x in Sukkur. Sindh's floods came down the rivers, not from local rain.

| Malaria: change by district | Weekly cases per reporting district |
|---|---|
| ![Malaria change by district](eda/charts/03_district_change_malaria.png) | ![Weekly cases by province](eda/charts/01_weekly_by_province.png) |

Method, all charts and limits: [`docs/eda.md`](docs/eda.md).

## Engineering decisions

| Decision | Why | Rejected alternative |
|---|---|---|
| **Incremental, idempotent ingest.** A manifest of the weeks already done lives in S3, uploads are skipped when their sha256 matches, and the state file is written last. | A re-run does no extra work and cannot corrupt state. If an upload fails, S3 never claims that week is done. | Re-scraping everything each week |
| **Event-driven Parquet conversion.** EventBridge triggers a Lambda that writes Parquet partitioned by year and week. | Athena scans only the weeks a query needs. There are no servers and no schedule to keep in step. | A Glue ETL job, which needs at least 1 DPU per run |
| **Partition projection, not a crawler.** | New weeks can be queried at once. No crawler runs and no `MSCK REPAIR`. | Glue crawler |
| **All modelling in SQL views on Athena.** Staging views, a star schema and 5 KPI views, deployed by CI on merge. | Views are always fresh and cost nothing to store; data contracts (name maps, aliases, year-neutral columns) are tested in CI. | Logic in pandas, or a second warehouse |
| **Census 2023 district names as the one standard.** | PDF names drift ("Quetat", "DBS", "Matai ri"). Every source maps to one key, and an `unmatched` view shows each new spelling. | Fuzzy matching at query time |
| **Study years live in config, not in code.** | To study the next flood season, you change one row. A test fails the build if a year is hard-coded in SQL. | Hard-coded 2024/2025 filters |
| **Cost guardrails.** The Athena workgroup has a 1 GB scan cap. Only the free tier and on-demand services are used. | The whole stack costs close to $0 a month. | An always-on warehouse |

More detail: [architecture](docs/architecture.md) · [idempotency, cost and monitoring](docs/operations.md) · [AWS lake](infra/README.md) · [KPI definitions](docs/kpis.md) · [data dictionary](docs/data_dictionary.md)

## Tech stack

| Layer | Tools |
|---|---|
| Ingestion | Python (PyMuPDF, pandas, boto3), Docker, GitHub Actions cron |
| Storage | Amazon S3: a raw zone (CSV, PDF) and a curated zone (Parquet) |
| Transformation | AWS Lambda (pyarrow), EventBridge, SQL |
| Catalog and query | AWS Glue Data Catalog, Amazon Athena |
| Operations | CloudFormation, CloudWatch alarms, SNS, scoped IAM policies |
| Quality and delivery | pytest with moto (no cloud needed), cfn-lint, Dependabot, CI on every PR, CD for the SQL views |

## Quick start

No cloud account is needed to explore the project:

```bash
pip install -r requirements-dev.txt
python -m pytest                   # the full suite: S3 and the NIH site are faked
python main.py scrape --latest 1   # download and parse the newest bulletin to data/raw/idsr/
python main.py charts              # rebuild the charts from eda/data/
```

To deploy to AWS (S3 bucket, GitHub secrets, the CloudFormation stack, then the Athena views), follow [`docs/setup.md`](docs/setup.md) and [`infra/README.md`](infra/README.md).

## Project status

| Part | Status |
|---|---|
| Weekly ingest, S3 raw zone, monitoring | Live, runs every Monday |
| AWS lake: Lambda, Glue, Athena, alerts | Live, deployed with CloudFormation |
| Athena staging, star schema and KPI views | Live, deployed by CI on merge |
| Dashboard (Looker Studio, via the Google Sheet export) | Live, 5 pages: [open the dashboard](https://datastudio.google.com/reporting/0f543025-1c8b-42f0-bdf9-717a28436129) |

## Repository map

```
main.py          one entry point: python main.py <weekly|scrape|upload|pakdata|athena|charts|sheets>
ingest/          scraper, PDF parser, S3 upload, the scheduled weekly job
infra/           CloudFormation template and the Lambda
athena/          Athena SQL: staging, star schema, KPI views, plus the deploy script
bi/              Google Sheet export for the dashboard, and the dashboard plan
eda/             chart script and its small summary data
docs/            architecture, setup, operations, KPIs, data dictionary, EDA
tests/           pytest suite
```

## Data and caveats

The data comes from [NIH Pakistan IDSR](https://www.nih.org.pk/phb/weekly-bulletin) weekly bulletins and the [pakdata](https://github.com/junaidaslam2006/pakData) package (2023 Census, ERA5 weather, 2022 flood exposure). The counts are **suspected** cases, not lab-confirmed. **Punjab does not report** to IDSR. The number of districts that report changes from week to week, so the project compares **rates per reporting district**, not raw totals. All sources, caveats and licences: [`docs/data.md`](docs/data.md).

## Authors

- **[Affan Ahmad Basra](https://github.com/AffanBasra)**: data pipeline, AWS lake, Athena model, CI/CD
- **[Amna Akhtar Nawabi](https://github.com/aanawabi)**: Athena model and KPIs, dashboard

## License

Code: [MIT](LICENSE). Data keeps its source licence: pakdata weather and World Bank data are CC BY 4.0, the census is PBS open data, and `pak_floods_2022` (UNOSAT via HDX) is **CC BY-SA 4.0**. IDSR data is credited to NIH Pakistan. No raw data files are committed to this repo. Details: [`docs/data.md`](docs/data.md).
