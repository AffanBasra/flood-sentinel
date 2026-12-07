# AWS lake (Athena)

`lake.yaml` is a CloudFormation stack that adds a query layer on AWS next to Snowflake:

```
raw/idsr/csv/*.csv --(S3 -> EventBridge "Object Created")--> Lambda lake_transform.py
    -> curated/idsr_cases/year=YYYY/epi_week=WW/part-0.parquet
    -> Glue Data Catalog table flood_sentinel.idsr_cases (partition projection)
    -> Athena workgroup flood_sentinel (1 GB scan cap per query)
Lambda errors -> CloudWatch alarm -> SNS email
```

| Piece | Why this choice |
|---|---|
| Lambda, not a Glue ETL job | One small file a week. Lambda runs in seconds inside the free tier; a Glue job bills a 1-minute minimum per DPU. |
| Parquet, partitioned by `year` / `epi_week` | Columnar and compressed, so Athena scans less. A query filtered on a week reads only that week's file. |
| Partition projection, not a crawler | Athena works out the partition paths from the table definition, so new weeks need no crawler run (which bills per run) and no `MSCK REPAIR`. |
| One file per week, overwritten on re-run | Idempotent: re-processing a week replaces its file rather than adding duplicates. |
| Checks in the Lambda | A CSV with missing columns, rows from another week or negative counts fails the invocation, stays out of the lake, and the alarm emails you. |
| Workgroup scan cap | No query can scan more than 1 GB (about half a cent), whatever is typed. |
| Inline Lambda code | The stack deploys from the console with no packaging step. A test keeps the inline copy identical to `lake_transform.py`, and CI runs `cfn-lint` on the template. |

## Deploy (console, about 10 minutes)

1. **Send S3 events to EventBridge** (one-time, on the existing bucket): S3 -> your bucket -> Properties -> Amazon EventBridge -> Edit -> On.
2. **Create the stack**: CloudFormation -> Create stack -> With new resources -> Upload a template file -> `infra/lake.yaml`.
   - Stack name `flood-sentinel-lake`.
   - `BucketName`: your bucket (the `S3_BUCKET` secret).
   - `AlertEmail`: your email.
   - `PandasLayerArn`: keep the default in `ap-south-1`. For another region, take the Python 3.12 ARN from the [AWS SDK for pandas layer list](https://aws-sdk-pandas.readthedocs.io/en/stable/layers.html).
   - Tick "I acknowledge that AWS CloudFormation might create IAM resources" and create.
3. **Confirm the email** from AWS Notifications (otherwise alarms are not delivered).
4. **Backfill the weeks already in S3**: Lambda -> `flood-sentinel-lake-transform` -> Test -> new event with body `{"backfill": true}` -> Test. The result shows `{"converted": N}`, one per weekly CSV.
5. **Query**: Athena -> Query editor -> workgroup `flood_sentinel` -> database `flood_sentinel`:

```sql
SELECT year, epi_week, SUM(cases) AS cases
FROM idsr_cases
WHERE year = 2025
GROUP BY year, epi_week
ORDER BY epi_week;
```

From then on, every CSV the Monday job uploads is converted within seconds.

To update the stack after a change to `lake.yaml`: CloudFormation -> the stack -> Update -> Replace current template.
To remove it: delete the stack. Curated files and Athena results in the bucket stay; delete `curated/` and `athena-results/` yourself if needed.

## Cost

All of it fits in the AWS free allowances at this data size (a few MB a week):

| Service | Use | Free allowance | Expected |
|---|---|---|---|
| Lambda | ~5 invocations a week, a few seconds each | 1M requests and 400,000 GB-s a month | $0 |
| EventBridge | S3 events to one rule | AWS service events are free | $0 |
| Glue Data Catalog | 1 database, 1 table | first 1M objects stored | $0 |
| Athena | $5 per TB scanned, 10 MB minimum per query | none | under $0.01 a month |
| CloudWatch | 1 alarm, logs kept 14 days | 10 alarms, 5 GB logs | $0 |
| SNS | email on failure | 1,000 emails a month | $0 |
| S3 | Parquet copy and query results, a few MB | | under $0.01 |
