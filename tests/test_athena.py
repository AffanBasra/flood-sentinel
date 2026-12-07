"""Tests for the Athena KPI layer: athena/*.sql (Trino views mirroring snowflake/04-06)
and athena/run.py (runs the SQL in the workgroup, then checks the KPI views have rows).
There is no Athena in CI, so the SQL is checked against the Snowflake files it mirrors,
and the runner against a fake client."""
import re

import pytest

from athena import run
from bi.export_kpis_to_sheets import VIEWS
from tests.helpers import ROOT
from tests.test_sql_contracts import code

ATHENA, SNOW = ROOT / "athena", ROOT / "snowflake"


def _rows(text, start):
    """Tuples of literals in the VALUES block that follows `start`."""
    block = text.split(start, 1)[1].split(";")[0]
    rows = re.findall(r"\(((?:'[^']*'|[^()'])*)\)", block)    # parens inside quotes are fine
    out = set()
    for r in rows:
        vals = re.findall(r"'([^']*)'|\b(NULL|TRUE|FALSE|\d+)\b", r, flags=re.I)
        out.add(tuple(s if s or not lit else lit.upper() for s, lit in vals))
    return {r for r in out if r}


def test_study_config_matches_snowflake():
    a = code(ATHENA / "01_staging.sql").split("VIEW study_config", 1)[1].split(";")[0]
    s = code(SNOW / "04_staging.sql").split("TABLE STAGING.STUDY_CONFIG", 1)[1].split(";")[0]
    assert re.findall(r"\b\d+\b", a) == re.findall(r"\b\d+\b", s)
    a_cols = re.findall(r"\w+", a.split("AS t (")[1].split(")")[0])
    assert a_cols == [c.lower() for c in re.findall(r"AS (\w+)", s)]


SEEDS = [  # (athena view, snowflake table)
    ("VIEW week_data_note", "TABLE STAGING.WEEK_DATA_NOTE"),
    ("VIEW district_name_override", "TABLE STAGING.DISTRICT_NAME_OVERRIDE"),
    ("VIEW extra_district", "TABLE STAGING.EXTRA_DISTRICT"),
    ("VIEW disease_alias AS", "TABLE STAGING.DISEASE_ALIAS"),
    ("VIEW district_weather_city", "TABLE STAGING.DISTRICT_WEATHER_CITY"),
]


@pytest.mark.parametrize("athena_view, snow_table", SEEDS)
def test_seed_data_matches_snowflake(athena_view, snow_table):
    a = _rows(code(ATHENA / "01_staging.sql"), athena_view)
    s = _rows(code(SNOW / "04_staging.sql"), snow_table)
    assert a and a == s


def test_dim_disease_matches_snowflake():
    a = _rows(code(ATHENA / "02_marts.sql"), "VIEW dim_disease")
    s = _rows(code(SNOW / "05_marts.sql"), "ANALYTICS.DIM_DISEASE AS")
    assert len(a) == 6 and a == s


def test_kpi_views_match_the_sheets_export():
    created = set(re.findall(r"CREATE OR REPLACE VIEW (kpi_\w+)", code(ATHENA / "03_kpi_views.sql")))
    assert created == {v.split(".")[-1].lower() for v in VIEWS} == set(run.KPI_VIEWS)


def test_years_come_from_study_config():
    marts, kpis = code(ATHENA / "02_marts.sql"), code(ATHENA / "03_kpi_views.sql")
    assert "study_config" in marts and "study_config" in kpis
    assert re.findall(r"\b20\d\d\b", kpis) == []
    assert re.findall(r"\b20\d\d\b", marts) == ["2000", "2099"]     # the dim_week calendar


def test_kpi_columns_match_snowflake():
    """Same KPI column names as Snowflake (lower case), so the Sheets tabs and the Looker
    report work from either source."""
    snow = code(SNOW / "06_kpi_views.sql").lower()
    athena = code(ATHENA / "03_kpi_views.sql")
    for col in ["avg_weekly_flood_baseline", "avg_weekly_flood_study", "ratio_flood_study_baseline",
                "ratio_pre_study_baseline", "baseline_adjusted_ratio", "min_avg_baseline_threshold",
                "cases_per_reporting_district", "cases_per_100k_reporting_pop", "completeness_pct",
                "weeks_after_rain_peak", "weeks_after_flood_ref"]:
        assert col in snow and f"AS {col}" in athena, col


def test_no_integer_division_on_counts():
    """Trino divides integers as integers (7 / 2 = 3); Snowflake does not. Every average
    and percentage must divide a double."""
    for f in ("02_marts.sql", "03_kpi_views.sql"):
        for line in code(ATHENA / f).splitlines():
            line = re.sub(r"'[^']*'", "''", line)      # ignore text such as 'Cholera / AWD'
            if " / " in line:
                assert "double" in line or "avg_weekly" in line or re.search(r"\bw\.(fs|fb|ps|pb)\b", line), line


# ---------------------------------------------------------------- runner
def test_split_statements_drops_comments_and_blanks():
    sql = "-- header\nCREATE VIEW a AS SELECT 1; -- note\n\n  \nCREATE VIEW b AS\nSELECT 'x;y';\n"
    assert run.split_statements(sql) == ["CREATE VIEW a AS SELECT 1", "CREATE VIEW b AS\nSELECT 'x;y'"]


class FakeAthena:
    """Each query succeeds at once, unless its text contains `fail`; counts come from `counts`."""

    def __init__(self, counts=None, fail=None):
        self.queries, self.counts, self.fail = [], counts or {}, fail

    def start_query_execution(self, QueryString, QueryExecutionContext, WorkGroup):
        self.queries.append(QueryString)
        assert QueryExecutionContext == {"Database": "flood_sentinel"} and WorkGroup == "flood_sentinel"
        return {"QueryExecutionId": str(len(self.queries) - 1)}

    def get_query_execution(self, QueryExecutionId):
        q = self.queries[int(QueryExecutionId)]
        ok = not (self.fail and self.fail in q)
        return {"QueryExecution": {"Status": {"State": "SUCCEEDED" if ok else "FAILED",
                                              "StateChangeReason": "line 1: boom"}}}

    def get_paginator(self, name):
        athena = self

        class P:
            def paginate(self, QueryExecutionId):
                q = athena.queries[int(QueryExecutionId)]
                view = q.split("FROM ")[-1].strip()
                n = athena.counts.get(view, 5)
                yield {"ResultSet": {"Rows": [{"Data": [{"VarCharValue": "n"}]},
                                              {"Data": [{"VarCharValue": str(n)}]}]}}
        return P()


def test_query_returns_a_dataframe():
    df = run.query(FakeAthena(), "SELECT count(*) AS n FROM kpi_hotspots")
    assert list(df.columns) == ["n"] and df.iloc[0, 0] == "5"


def test_deploy_runs_every_statement_in_order_then_checks_kpis():
    fake = FakeAthena(counts={"district_name_unmatched": 0})
    assert run.deploy(fake) == 0
    statements = [q for f in run.SQL_FILES for q in run.split_statements((ATHENA / f).read_text(encoding="utf-8"))]
    assert fake.queries[:len(statements)] == statements
    checks = [*run.KPI_VIEWS, "district_name_unmatched"]
    assert fake.queries[len(statements):] == [f"SELECT count(*) AS n FROM {v}" for v in checks]


def test_deploy_stops_at_the_first_failed_statement():
    fake = FakeAthena(fail="VIEW dim_week")
    with pytest.raises(RuntimeError, match="boom"):
        run.deploy(fake)
    assert not any("kpi_" in q for q in fake.queries)


def test_deploy_fails_when_a_kpi_view_is_empty():
    assert run.deploy(FakeAthena(counts={"kpi_hotspots": 0, "district_name_unmatched": 0})) == 1


def test_deploy_logs_the_unmatched_district_names(caplog):
    """The run log names them, so the fix (an override row) needs no extra query."""
    fake = FakeAthena(counts={"district_name_unmatched": 2})
    with caplog.at_level("WARNING"):
        assert run.deploy(fake) == 0                       # a warning, not a failure
    assert fake.queries[-1] == "SELECT source, province, district_raw, issue FROM district_name_unmatched"
    assert "2 district name(s) have no census match" in caplog.text
