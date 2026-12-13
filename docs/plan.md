# Team plan (2 people)

The course asks for one platform, understood fully, so the project runs on AWS only: S3, Lambda, Glue and Athena, with GitHub Actions for the schedule and CI. An earlier Snowflake version of the model was removed; it is in the git history.

## Split

| Affan: ingest, AWS lake, CI/CD | Amna: Athena model and KPIs, dashboard |
|---|---|
| `scrape_idsr.py`: download + parse PDFs to the CSV contract | Own and explain `athena/01_staging.sql` to `03_kpi_views.sql` |
| `load_pakdata.py`, `upload_to_s3.py`, `weekly.py` | Keep `district_name_unmatched` empty (override rows + `district_map.csv`) |
| `infra/lake.yaml`: Lambda, Glue, Athena workgroup, alarm | Check KPIs against the PDFs; tune hotspot thresholds in `dim_disease` |
| Workflows and repo secrets | Google Sheet export setup and the Looker Studio report (5 pages, `bi/README.md`) |
| Parsing QA: spot check bulletins against PDFs | Dashboard caveats and data-quality page |

Shared: README, caveats, final presentation.

## Status

| Part | Owner | Status |
|---|---|---|
| Weekly ingest, S3 raw zone, monitoring | Affan | Live |
| AWS lake and Athena views | Affan built, Amna owns the explanation | Live, deployed by CI |
| Google Sheet export | Amna (setup), Affan (secrets) | Live, runs every Monday after the ingest |
| Looker Studio dashboard | Amna | Done, 5 pages: [open the dashboard](https://datastudio.google.com/reporting/0f543025-1c8b-42f0-bdf9-717a28436129) |

Definition of done: weekly Action green, Athena views deployed and non-empty, unmatched names empty, report shared, and both members can explain every KPI.
