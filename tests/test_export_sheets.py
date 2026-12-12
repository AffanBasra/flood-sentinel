"""Tests for bi/export_kpis_to_sheets.py with Athena and Google Sheets faked."""
import gspread
import pandas as pd
import pytest

from bi import export_kpis_to_sheets as exp


class FakeSheet:
    def __init__(self):
        self.cleared, self.data = False, None

    def clear(self):
        self.cleared = True

    def update(self, data, value_input_option=None):
        self.data = data


class FakeBook:
    def __init__(self, existing):
        self.tabs = {t: FakeSheet() for t in existing}
        self.added = []

    def worksheet(self, name):
        if name not in self.tabs:
            raise gspread.WorksheetNotFound(name)
        return self.tabs[name]

    def add_worksheet(self, name, rows, cols):
        self.added.append(name)
        self.tabs[name] = FakeSheet()
        return self.tabs[name]


@pytest.fixture
def env(monkeypatch):
    for k, v in {"GOOGLE_SHEET_ID": "sheet", "GOOGLE_SERVICE_ACCOUNT_JSON": "key.json",
                 "AWS_REGION": "ap-south-1"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(exp, "load_dotenv", lambda: None)


def test_exports_the_kpi_views_and_the_rain_view():
    assert exp.VIEWS[:5] == list(exp.athena_run.KPI_VIEWS)
    assert exp.VIEWS[-1] == "v_rain_vs_cases"


def test_every_view_becomes_a_tab_with_nulls_blanked(env, monkeypatch):
    book, queries = FakeBook(existing=["kpi_hotspots"]), []
    monkeypatch.setattr(exp.gspread, "service_account", lambda filename: type("C", (), {"open_by_key": lambda self, k: book})())
    monkeypatch.setattr(exp.boto3, "client", lambda name, **kw: name)
    monkeypatch.setattr(exp.athena_run, "query",
                        lambda client, sql: queries.append((client, sql))
                        or pd.DataFrame({"week": ["2025-07-07"], "cases": ["1.5"], "note": [None]}))
    assert exp.main() == 0

    assert queries == [("athena", f"SELECT * FROM {v}") for v in exp.VIEWS]
    assert book.tabs["kpi_hotspots"].cleared
    assert sorted(book.added) == sorted(v for v in exp.VIEWS if v != "kpi_hotspots")
    assert book.tabs["kpi_weekly_province"].data == [["week", "cases", "note"], ["2025-07-07", "1.5", ""]]
