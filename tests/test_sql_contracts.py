"""Static checks on the Athena SQL and the reference data. There is no Athena in CI,
so these check the contracts between files rather than running the SQL."""
import csv
import re

from ingest.scrape_idsr import NAME_DROP, NAME_FIX
from tests.helpers import ROOT

SQL = ROOT / "athena"


def code(path):
    """SQL text without -- comments."""
    return "\n".join(line.split("--")[0] for line in path.read_text(encoding="utf-8").splitlines())


def name_key(s):  # same as the inline name key in athena/01_staging.sql
    return re.sub(r"[^A-Za-z]", "", s).lower()


# ---------------------------------------------------------------- study years are configurable
def test_study_config_defines_years_and_windows():
    staging = code(SQL / "01_staging.sql")
    assert "CREATE OR REPLACE VIEW study_config" in staging
    for col in ["baseline_year", "study_year", "study_week_from", "study_week_to", "pre_week_from",
                "pre_week_to", "flood_week_from", "flood_week_to", "flood_ref_week"]:
        assert col in staging, col
    assert "CREATE OR REPLACE VIEW week_data_note" in staging
    assert "IN (2024, 2025)" not in staging


def test_kpi_columns_are_year_neutral():
    """No study year in column names. Census columns (population_2023/2017) name a data
    vintage, not the study year, so they are allowed."""
    year_col = r"\b(?!population_)[a-z_]+_20\d\d\b"
    kpis = code(SQL / "03_kpi_views.sql")
    assert re.findall(year_col, kpis) == []
    for col in ["avg_weekly_flood_baseline", "avg_weekly_flood_study", "ratio_flood_study_baseline",
                "ratio_pre_study_baseline", "baseline_adjusted_ratio", "min_avg_baseline_threshold"]:
        assert col in kpis, col
    docs = (ROOT / "docs" / "data_dictionary.md").read_text(encoding="utf-8")
    assert re.findall(year_col, docs, flags=re.I) == []


# ---------------------------------------------------------------- disease aliases
def test_disease_aliases_cover_every_disease_once():
    block = code(SQL / "01_staging.sql").split("VIEW disease_alias AS")[1].split(";")[0]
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
    block = code(SQL / "01_staging.sql").split("VIEW district_name_override AS")[1].split(";")[0]
    rows = re.findall(r"\('([^']+)',\s*'([^']+)',\s*(NULL|'[^']*')\)", block)
    return {name_key(raw): (None if std == "NULL" else std.strip("'")) for _, raw, std in rows}


def test_overrides_are_found():
    assert len(_overrides()) > 50


def test_scraper_name_fixes_agree_with_district_map():
    m = {r["district_raw"]: r["district_std"] for r in _district_map()}
    for (_province, raw), fixed in NAME_FIX.items():
        assert m.get(raw) == fixed, raw
    for raw in NAME_DROP:
        assert m.get(raw) == "", raw


def test_district_map_agrees_with_sql_overrides():
    """Every name in the reference CSV whose key differs from its census name needs an
    override in district_name_override pointing at that census name."""
    ovr = _overrides()
    for r in _district_map():
        raw, census = r["district_raw"], r["census_district"]
        if not r["district_std"]:
            assert name_key(raw) in ovr and ovr[name_key(raw)] is None, raw
        elif census and name_key(raw) != name_key(census):
            assert ovr.get(name_key(raw)) == census, raw
