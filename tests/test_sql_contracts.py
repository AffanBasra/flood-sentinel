"""Static checks on the Snowflake SQL and reference data. There is no Snowflake in CI,
so these check the contracts between files rather than running the SQL."""
import csv
import re

from bi.export_kpis_to_sheets import VIEWS
from ingest.scrape_idsr import NAME_DROP, NAME_FIX
from tests.helpers import ROOT

SQL = ROOT / "snowflake"


def code(path):
    """SQL text without -- comments."""
    return "\n".join(line.split("--")[0] for line in path.read_text(encoding="utf-8").splitlines())


def name_key(s):  # same as STAGING.NAME_KEY
    return re.sub(r"[^A-Za-z]", "", s).lower()


# ---------------------------------------------------------------- KPI contract
def test_kpi_views_match_the_sheets_export():
    created = set(re.findall(r"CREATE OR REPLACE VIEW (ANALYTICS\.KPI_\w+)", code(SQL / "06_kpi_views.sql")))
    assert created == set(VIEWS)


# ---------------------------------------------------------------- study years are configurable
def test_study_config_table_defines_years_and_windows():
    staging = code(SQL / "04_staging.sql")
    assert "CREATE OR REPLACE TABLE STAGING.STUDY_CONFIG" in staging
    for col in ["BASELINE_YEAR", "STUDY_YEAR", "STUDY_WEEK_FROM", "STUDY_WEEK_TO", "PRE_WEEK_FROM",
                "PRE_WEEK_TO", "FLOOD_WEEK_FROM", "FLOOD_WEEK_TO", "FLOOD_REF_WEEK"]:
        assert col in staging, col
    assert "CREATE OR REPLACE TABLE STAGING.WEEK_DATA_NOTE" in staging


def test_marts_and_kpis_read_years_from_config_not_literals():
    marts, kpis = code(SQL / "05_marts.sql"), code(SQL / "06_kpi_views.sql")
    assert "STAGING.STUDY_CONFIG" in marts and "STAGING.STUDY_CONFIG" in kpis
    assert re.findall(r"\b20\d\d\b", kpis) == []
    # 05 may only use year literals to set the DIM_WEEK calendar range
    bad = [ln for ln in marts.splitlines() if re.search(r"\b20\d\d\b", ln) and "AS YEAR" not in ln]
    assert bad == []
    assert "IN (2024, 2025)" not in code(SQL / "04_staging.sql")


def test_kpi_columns_are_year_neutral():
    """No study year in column names. Census columns (POPULATION_2023/2017) name a data
    vintage, not the study year, so they are allowed."""
    year_col = r"\b(?!POPULATION_)[A-Z_]+_20\d\d\b"
    kpis = code(SQL / "06_kpi_views.sql")
    assert re.findall(year_col, kpis) == []
    for col in ["AVG_WEEKLY_FLOOD_BASELINE", "AVG_WEEKLY_FLOOD_STUDY", "RATIO_FLOOD_STUDY_BASELINE",
                "RATIO_PRE_STUDY_BASELINE", "BASELINE_ADJUSTED_RATIO", "MIN_AVG_BASELINE_THRESHOLD"]:
        assert col in kpis, col
    docs = (ROOT / "docs" / "data_dictionary.md").read_text(encoding="utf-8")
    assert re.findall(year_col, docs) == []


# ---------------------------------------------------------------- disease aliases
def test_disease_aliases_cover_every_disease_once():
    block = code(SQL / "04_staging.sql").split("STAGING.DISEASE_ALIAS (")[1].split(";")[0]
    pairs = re.findall(r"\('([^']+)',\s*'([^']+)'\)", block)
    by_key = {}
    for alias, disease in pairs:
        by_key.setdefault(name_key(alias), set()).add(disease)
    assert all(len(v) == 1 for v in by_key.values())
    for key in ["adnoncholera", "bdiarrhea", "awdscholera", "malaria", "typhoid", "dengue"]:
        assert key in by_key, key
    assert {d for v in by_key.values() for d in v} == {
        "malaria", "acute_diarrhoea", "bloody_diarrhoea", "typhoid", "cholera_awd", "dengue"}


# ---------------------------------------------------------------- district names
def _district_map():
    with open(ROOT / "data" / "reference" / "district_map.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def _overrides():
    block = code(SQL / "04_staging.sql").split("STAGING.DISTRICT_NAME_OVERRIDE (")[1].split(";")[0]
    rows = re.findall(r"\('([^']+)',\s*'([^']+)',\s*(NULL|'[^']*')\)", block)
    return {name_key(raw): (None if std == "NULL" else std.strip("'")) for _, raw, std in rows}


def test_scraper_name_fixes_agree_with_district_map():
    m = {r["district_raw"]: r["district_std"] for r in _district_map()}
    for (_province, raw), fixed in NAME_FIX.items():
        assert m.get(raw) == fixed, raw
    for raw in NAME_DROP:
        assert m.get(raw) == "", raw


def test_district_map_agrees_with_sql_overrides():
    """Every name in the reference CSV whose key differs from its census name needs an
    override in STAGING.DISTRICT_NAME_OVERRIDE pointing at that census name."""
    ovr = _overrides()
    for r in _district_map():
        raw, census = r["district_raw"], r["census_district"]
        if not r["district_std"]:
            assert name_key(raw) in ovr and ovr[name_key(raw)] is None, raw
        elif census and name_key(raw) != name_key(census):
            assert ovr.get(name_key(raw)) == census, raw
