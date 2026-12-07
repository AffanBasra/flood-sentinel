"""Tests for infra/lake_transform.py: the Lambda that turns each weekly IDSR CSV in raw/
into Parquet in curated/, partitioned by year and epi_week, for Athena. S3 is moto."""
import io

import pandas as pd
import pytest

from infra import lake_transform as lt
from tests.helpers import BUCKET, s3_keys

CSV = (b"year,epi_week,province,district,disease,cases,source_pdf\n"
       b"2025,30,Sindh,Dadu,Malaria,120,IDSR_2025_W30.pdf\n"
       b"2025,30,Sindh,Hyderabad,Typhoid,7,IDSR_2025_W30.pdf\n")


def test_target_key_partitions_by_year_and_week():
    assert lt.target_key("raw/idsr/csv/idsr_cases_2025_w30.csv") == \
        "curated/idsr_cases/year=2025/epi_week=30/part-0.parquet"
    assert lt.target_key("raw/idsr/csv/idsr_cases_2024_w7.csv") == \
        "curated/idsr_cases/year=2024/epi_week=7/part-0.parquet"
    assert lt.target_key("raw/idsr/manifest.csv") is None


def test_to_parquet_keeps_rows_and_drops_partition_columns():
    data, rows = lt.to_parquet(CSV, 2025, 30)
    df = pd.read_parquet(io.BytesIO(data))
    assert rows == 2
    assert list(df.columns) == lt.COLUMNS
    assert df["cases"].dtype == "int64" and df["cases"].tolist() == [120, 7]


@pytest.mark.parametrize("csv, why", [
    (CSV.replace(b"2025,30,Sindh,Dadu", b"2024,30,Sindh,Dadu"), "week"),
    (CSV.replace(b"Malaria,120", b"Malaria,-1"), "negative"),
    (CSV.replace(b"source_pdf", b"pdf"), "column"),
])
def test_to_parquet_rejects_bad_data(csv, why):
    """Data quality gate: a bad file fails the Lambda (and the alarm emails) instead of
    landing in the lake."""
    with pytest.raises(ValueError, match=why):
        lt.to_parquet(csv, 2025, 30)


def _event(key):
    return {"detail-type": "Object Created", "detail": {"bucket": {"name": BUCKET}, "object": {"key": key}}}


def test_handler_converts_the_new_csv(s3, monkeypatch):
    monkeypatch.setenv("BUCKET", BUCKET)
    s3.put_object(Bucket=BUCKET, Key="raw/idsr/csv/idsr_cases_2025_w30.csv", Body=CSV)
    assert lt.handler(_event("raw/idsr/csv/idsr_cases_2025_w30.csv"), None) == {"converted": 1}
    assert s3_keys(s3, "curated/") == ["curated/idsr_cases/year=2025/epi_week=30/part-0.parquet"]


CENSUS = (b"district_code,province,division,district,area_sq_km,population_2023,male,population_2017,"
          b"urban_pct,literacy_rate_pct,hh_drinking_water_inside_pct,hh_no_toilet_pct\n"
          b"101,Sindh,Hyderabad,Dadu,7866,1742320,900000,1550390,24.5,,30.1,20.2\n")


def test_target_key_for_reference_data():
    assert lt.target_key("raw/pakdata/pak_census_districts.csv") == "curated/pak_census_districts/data.parquet"
    assert lt.target_key("raw/pakdata/pak_economy.csv") is None      # not used by the KPIs
    assert lt.target_key("raw/pakdata/other.csv") is None


def test_reference_csv_keeps_declared_columns_as_text():
    """Like Snowflake RAW: only the declared columns, all text; typing happens in views.
    Blanks stay empty strings, so TRY_CAST in Athena turns them into NULL."""
    data, rows = lt.ref_to_parquet(CENSUS, "pak_census_districts")
    df = pd.read_parquet(io.BytesIO(data))
    assert rows == 1
    assert list(df.columns) == lt.REF["pak_census_districts"]
    assert df.loc[0, "population_2023"] == "1742320" and df.loc[0, "literacy_rate_pct"] == ""


def test_reference_csv_missing_a_column_is_rejected():
    with pytest.raises(ValueError, match="column"):
        lt.ref_to_parquet(CENSUS.replace(b"population_2023", b"pop"), "pak_census_districts")


def test_handler_converts_reference_data(s3, monkeypatch):
    monkeypatch.setenv("BUCKET", BUCKET)
    s3.put_object(Bucket=BUCKET, Key="raw/pakdata/pak_census_districts.csv", Body=CENSUS)
    assert lt.handler(_event("raw/pakdata/pak_census_districts.csv"), None) == {"converted": 1}
    assert lt.handler({"backfill": True}, None) == {"converted": 1}
    assert s3_keys(s3, "curated/") == ["curated/pak_census_districts/data.parquet"]


def test_handler_backfill_converts_every_csv_and_is_idempotent(s3, monkeypatch):
    monkeypatch.setenv("BUCKET", BUCKET)
    for week in (30, 31):
        s3.put_object(Bucket=BUCKET, Key=f"raw/idsr/csv/idsr_cases_2025_w{week}.csv",
                      Body=CSV.replace(b"2025,30", f"2025,{week}".encode()))
    assert lt.handler({"backfill": True}, None) == {"converted": 2}
    first = s3_keys(s3, "curated/")
    assert lt.handler({"backfill": True}, None) == {"converted": 2}
    assert s3_keys(s3, "curated/") == first and len(first) == 2
