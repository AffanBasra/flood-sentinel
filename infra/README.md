# AWS lake (Athena)

`lake.yaml` is a CloudFormation stack that adds a query layer on AWS next to Snowflake:

```
raw/idsr/csv/*.csv, raw/pakdata/*.csv --(S3 -> EventBridge "Object Created")--> Lambda lake_transform.py
    -> curated/idsr_cases/year=YYYY/epi_week=WW/part-0.parquet      (checked, typed)
    -> curated/pak_census_districts|pak_weather|pak_floods_2022/data.parquet   (reference, as text)
    -> Glue Data Catalog database flood_sentinel (idsr_cases uses partition projection)
    -> Athena workgroup flood_sentinel (1 GB scan cap per query)
Lambda errors -> CloudWatch alarm -> SNS email
```

| Table | Source | Columns |
|---|---|---|
| `idsr_cases` | weekly IDSR CSVs | typed; partitions `year`, `epi_week` |
| `pak_census_districts`, `pak_weather`, `pak_floods_2022` | pakdata reference CSVs (`reference-data` workflow) | only the columns the KPIs use, all text, like Snowflake `RAW`; the views type them with `TRY_CAST` |

| Piece | Why this choice |
|---|---|
| Lambda, not a Glue ETL job | One small file a week. Lambda runs in seconds inside the free tier; a Glue job bills a 1-minute minimum per DPU. |
| Parquet, partitioned by `year` / `epi_week` | Columnar and compressed, so Athena scans less. A query filtered on a week reads only that week's file. |
| Partition projection, not a crawler | Athena works out the partition paths from the table definition, so new weeks need no crawler run (which bills per run) and no `MSCK REPAIR`. The year range is 2020-2039: an unfiltered query checks every projected year x week location, and a 100-year range made each KPI query take 25-40 s. Widen it before studying a year outside the range. |
| One file per week, overwritten on re-run | Idempotent: re-processing a week replaces its file rather than adding duplicates. |
| Checks in the Lambda | A CSV with missing columns, rows from another week or negative counts fails the invocation, stays out of the lake, and the alarm emails you. |
| Workgroup scan cap | No query can scan more than 1 GB (about half a cent), whatever is typed. |
| Reference data as text | Mirrors Snowflake `RAW` (all `VARCHAR`): loading never fails on a type, typing is done once in the views, and columns are picked by name, so a reordered pakdata CSV still loads. |
| Inline Lambda code | The stack deploys from the console with no packaging step. A test keeps the inline copy identical to `lake_transform.py`, and CI runs `cfn-lint` on the template. |

## Deploy (console, about 10 minutes)

1. **Send S3 events to EventBridge** (one-time, on the existing bucket): S3 -> your bucket -> Properties -> Amazon EventBridge -> Edit -> On.
2. **Create the stack**: CloudFormation -> Create stack -> With new resources -> Upload a template file -> `infra/lake.yaml`.
   - Stack name `flood-sentinel-lake`.
   - `BucketName`: your bucket (the `S3_BUCKET` secret).
   - `AlertEmail`: your email.
   - `PandasLayerArn`: keep the default in `ap-south-1`. For another region, take the Python 3.12 ARN from the [AWS SDK for pandas layer list](https://aws-sdk-pandas.readthedocs.io/en/stable/layers.html).
   - `GitHubUserName`: the IAM user whose keys are in the GitHub secrets. It gets the `flood-sentinel-athena-access` policy: queries in this workgroup, views in this database, read `curated/`, write `athena-results/`. Leave it empty to attach nothing.
   - Tick "I acknowledge that AWS CloudFormation might create IAM resources" and create.
3. **Confirm the email** from AWS Notifications (otherwise alarms are not delivered).
4. **Backfill the weeks already in S3**: Lambda -> `flood-sentinel-lake-transform` -> Test -> new event with body `{"backfill": true}` -> Test. The result shows `{"converted": N}`, one per weekly CSV.
5. **Load the reference data**: Actions -> reference-data -> Run workflow. It uploads the pakdata CSVs to `raw/pakdata/`, and each upload is converted within seconds.
6. **Create the KPI views**: Actions -> athena-views -> Run workflow (it also runs by itself whenever a change to `athena/` is merged). It creates every view in `athena/01-03` in order, then fails if any KPI view is empty. Locally: `python main.py athena`.
7. **Query**: Athena -> Query editor -> workgroup `flood_sentinel` -> database `flood_sentinel`:

```sql
SELECT year, epi_week, SUM(cases) AS cases
FROM idsr_cases
WHERE year = 2025
GROUP BY year, epi_week
ORDER BY epi_week;
```

```sql
SELECT * FROM kpi_hotspots ORDER BY ratio_flood_study_baseline DESC;
SELECT * FROM district_name_unmatched;   -- should be empty
```

From then on, every CSV the Monday job uploads is converted within seconds, and the views read it at query time (no rebuild step).

## KPI views (`athena/`)

The same model as `snowflake/04-06`, in Athena SQL, as views: `01_staging.sql` (study settings, seed data, cleaning), `02_marts.sql` (star schema), `03_kpi_views.sql` (the five KPI views). Column names match Snowflake in lower case, so the Sheets export and the Looker report work from either warehouse. Differences forced by Athena: no SQL functions (name key and province rules are inline), seed tables are views over `VALUES` (a test keeps the rows equal to Snowflake's), and integer counts are cast to double before dividing (Trino's `7 / 2` is `3`).

The Sheets export reads Athena by default. Set the repo variable `KPI_SOURCE` to `snowflake` to read Snowflake instead.

To update the stack after a change to `lake.yaml`: CloudFormation -> the stack -> Update -> Replace existing template -> upload the new `lake.yaml`, keep the parameters. Then run the Lambda test event `{"backfill": true}` again if the change affects existing files.
To remove it: delete the stack. Curated files and Athena results in the bucket stay; delete `curated/` and `athena-results/` yourself if needed.

## Cost

All of it fits in the AWS free allowances at this data size (a few MB a week):

| Service | Use | Free allowance | Expected |
|---|---|---|---|
| Lambda | ~5 invocations a week, a few seconds each | 1M requests and 400,000 GB-s a month | $0 |
| EventBridge | S3 events to one rule | AWS service events are free | $0 |
| Glue Data Catalog | 1 database, 1 table | first 1M objects stored | $0 |
| Athena | $5 per TB scanned, 10 MB minimum per query; creating views scans nothing | none | under $0.01 a month (deploy checks and the weekly export each read a few MB) |
| CloudWatch | 1 alarm, logs kept 14 days | 10 alarms, 5 GB logs | $0 |
| SNS | email on failure | 1,000 emails a month | $0 |
| S3 | Parquet copy and query results, a few MB | | under $0.01 |
