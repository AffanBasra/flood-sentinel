"""Lambda: CSVs in raw/ -> Parquet in curated/, for Athena.

- raw/idsr/csv/idsr_cases_<y>_w<w>.csv -> curated/idsr_cases/year=<y>/epi_week=<w>/ (checked, typed)
- raw/pakdata/<name>.csv -> curated/<name>/data.parquet (declared columns, all text)
Runs on EventBridge "Object Created" events for those prefixes; {"backfill": true}
converts everything. Each file has one fixed target that a re-run overwrites, so re-runs
are idempotent. A file that fails the checks raises: the invocation fails and the
errors alarm emails. Deployed inline by infra/lake.yaml; keep the two identical."""
import io
import json
import os
import re

import boto3
import pandas as pd

SRC = ("raw/idsr/csv/", "raw/pakdata/")
DST = "curated/idsr_cases"
KEY_RE = re.compile(r"raw/idsr/csv/idsr_cases_(\d{4})_w(\d{1,2})\.csv")
REF_RE = re.compile(r"raw/pakdata/(\w+)\.csv")
COLUMNS = ["province", "district", "disease", "cases", "source_pdf"]
# pakdata columns the KPIs use (as in snowflake/02_raw_tables.sql); typed in Athena views
REF = {
    "pak_census_districts": [
        "district_code", "province", "division", "district", "area_sq_km", "population_2023",
        "population_2017", "urban_pct", "literacy_rate_pct", "hh_drinking_water_inside_pct",
        "hh_no_toilet_pct"],
    "pak_weather": ["date", "city", "province", "temp_mean_c", "precip_mm", "rain_mm",
                    "rel_humidity_mean_pct"],
    "pak_floods_2022": ["province", "district", "flood_extent_aug01_31_km2",
                        "pop_exposed_aug01_31", "pop_exposed_share_aug01_31"],
}


def target_key(key):
    if m := KEY_RE.fullmatch(key):
        return f"{DST}/year={int(m[1])}/epi_week={int(m[2])}/part-0.parquet"
    if (m := REF_RE.fullmatch(key)) and m[1] in REF:
        return f"curated/{m[1]}/data.parquet"
    return None


def _parquet(df):
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return buf.getvalue(), len(df)


def _need(df, cols):
    missing = set(cols) - set(df.columns)
    if missing:
        raise ValueError(f"missing column(s): {sorted(missing)}")


def to_parquet(csv_bytes, year, week):
    df = pd.read_csv(io.BytesIO(csv_bytes))
    _need(df, COLUMNS + ["year", "epi_week"])
    if not ((df["year"] == year) & (df["epi_week"] == week)).all():
        raise ValueError(f"rows from another year/week than {year}-W{week:02d}")
    if (df["cases"] < 0).any():
        raise ValueError("negative case counts")
    return _parquet(df[COLUMNS].astype({"cases": "int64"}))


def ref_to_parquet(csv_bytes, name):
    df = pd.read_csv(io.BytesIO(csv_bytes), dtype=str, keep_default_na=False)
    _need(df, REF[name])
    if df.empty:
        raise ValueError("no rows")
    return _parquet(df[REF[name]])


def convert(s3, bucket, key):
    dst = target_key(key)
    if dst is None:
        return None
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
    if m := KEY_RE.fullmatch(key):
        data, rows = to_parquet(body, int(m[1]), int(m[2]))
    else:
        data, rows = ref_to_parquet(body, REF_RE.fullmatch(key)[1])
    s3.put_object(Bucket=bucket, Key=dst, Body=data)
    print(json.dumps({"src": key, "dst": dst, "rows": rows}))
    return dst


def handler(event, context):
    bucket = os.environ["BUCKET"]
    s3 = boto3.client("s3")
    if event.get("backfill"):
        pages = [p for prefix in SRC for p in
                 s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)]
        keys = [o["Key"] for p in pages for o in p.get("Contents", [])]
    else:
        keys = [event["detail"]["object"]["key"]]
    done = [k for k in keys if convert(s3, bucket, k)]
    return {"converted": len(done)}
