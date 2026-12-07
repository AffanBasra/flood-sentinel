"""Lambda: weekly IDSR CSV in raw/ -> Parquet in curated/, for Athena.

Runs on EventBridge "Object Created" events for raw/idsr/csv/*.csv. Invoke it with
{"backfill": true} to convert every CSV already in the bucket. Each week is one file
that a re-run overwrites, so re-runs are idempotent. A file that fails the checks
raises, which fails the invocation and triggers the errors alarm.
Deployed inline by infra/lake.yaml; keep the two identical (a test checks)."""
import io
import json
import os
import re

import boto3
import pandas as pd

SRC = "raw/idsr/csv/"
DST = "curated/idsr_cases"
KEY_RE = re.compile(r"idsr_cases_(\d{4})_w(\d{1,2})\.csv$")
COLUMNS = ["province", "district", "disease", "cases", "source_pdf"]


def target_key(key):
    m = KEY_RE.search(key)
    if not m:
        return None
    return f"{DST}/year={int(m[1])}/epi_week={int(m[2])}/part-0.parquet"


def to_parquet(csv_bytes, year, week):
    df = pd.read_csv(io.BytesIO(csv_bytes))
    missing = set(COLUMNS + ["year", "epi_week"]) - set(df.columns)
    if missing:
        raise ValueError(f"missing column(s): {sorted(missing)}")
    if not ((df["year"] == year) & (df["epi_week"] == week)).all():
        raise ValueError(f"rows from another year/week than {year}-W{week:02d}")
    if (df["cases"] < 0).any():
        raise ValueError("negative case counts")
    df = df[COLUMNS].astype({"cases": "int64"})
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue(), len(df)


def convert(s3, bucket, key):
    dst = target_key(key)
    if dst is None:
        return None
    m = KEY_RE.search(key)
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    data, rows = to_parquet(body, int(m[1]), int(m[2]))
    s3.put_object(Bucket=bucket, Key=dst, Body=data)
    print(json.dumps({"src": key, "dst": dst, "rows": rows}))
    return dst


def handler(event, context):
    bucket = os.environ["BUCKET"]
    s3 = boto3.client("s3")
    if event.get("backfill"):
        pages = s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=SRC)
        keys = [o["Key"] for p in pages for o in p.get("Contents", [])]
    else:
        keys = [event["detail"]["object"]["key"]]
    done = [k for k in keys if convert(s3, bucket, k)]
    return {"converted": len(done)}
