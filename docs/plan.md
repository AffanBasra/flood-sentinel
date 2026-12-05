# Team plan (2 people, 2 weeks)

## Split

| Person A: ingest, S3, GitHub Actions | Person B: Snowflake, Looker Studio |
|---|---|
| `scrape_idsr.py`: download + parse PDFs to CSV contract | Run `01` to `03`, storage integration with A |
| `load_pakdata.py`, `upload_to_s3.py` | `04_staging.sql`: name mapping until unmatched list is empty |
| S3 bucket + IAM role for Snowflake | `05_marts.sql`, `06_kpi_views.sql`, check numbers |
| `weekly_ingest.yml` + repo secrets | `07_tasks.sql` (resume, then suspend at the end) |
| Parsing QA: spot check 5 bulletins against PDFs | Looker Studio report (5 pages) |

Shared: README, caveats, final presentation.

## Timeline

| Day | Person A | Person B |
|---|---|---|
| **1 (most of the build)** | Bucket + IAM role; `make pakdata upload`; scraper downloads all 2024-2025 PDFs; first parser pass | Snowflake setup `01`-`03`; load pakdata; `04`-`05` running on a hand-made sample IDSR CSV |
| 2 | Parser covers all 3 provinces; full CSV upload | Load real IDSR; fix district names; `06` views |
| 3-4 | Parser QA, fix edge cases (merged cells, renamed diseases) | Check KPIs against PDFs; tune hotspot guards |
| 5-7 | GitHub Action + secrets; test `workflow_dispatch` | `07_tasks.sql`; Looker Studio pages 1-3 |
| 8-10 | Help with report; write data caveats | Looker Studio pages 4-5; polish |
| 11-14 | Buffer, final run, slides | Buffer, final run, slides; suspend tasks |

Definition of done: weekly Action green, tasks ran once on schedule, unmatched names empty, report shared.
