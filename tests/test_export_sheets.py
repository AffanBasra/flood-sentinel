"""Tests for bi/export_kpis_to_sheets.py with Snowflake and Google Sheets faked."""
import datetime as dt
from decimal import Decimal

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
    for k, v in {"SNOWFLAKE_ACCOUNT": "a", "SNOWFLAKE_USER": "u", "SNOWFLAKE_PASSWORD": "p",
                 "SNOWFLAKE_DATABASE": "FLOOD_SENTINEL", "GOOGLE_SHEET_ID": "sheet",
                 "GOOGLE_SERVICE_ACCOUNT_JSON": "key.json"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("SNOWFLAKE_PRIVATE_KEY_FILE", raising=False)
    monkeypatch.setattr(exp, "load_dotenv", lambda: None)


def test_athena_source_reads_the_same_views(env, monkeypatch):
    """KPI_SOURCE=athena reads flood_sentinel.kpi_* through Athena, same tabs as Snowflake."""
    monkeypatch.setenv("KPI_SOURCE", "athena")
    book, queries = FakeBook(existing=[]), []
    monkeypatch.setattr(exp.gspread, "service_account", lambda filename: type("C", (), {"open_by_key": lambda self, k: book})())
    monkeypatch.setattr(exp.boto3, "client", lambda name, **kw: name)
    monkeypatch.setattr(exp.athena_run, "query",
                        lambda client, sql: queries.append((client, sql)) or pd.DataFrame({"a": ["1"]}))
    assert exp.main() == 0
    assert queries == [("athena", f"SELECT * FROM {v.split('.')[-1].lower()}") for v in exp.VIEWS]
    assert sorted(book.tabs) == sorted(v.split(".")[-1].lower() for v in exp.VIEWS)
    assert book.tabs["kpi_hotspots"].data == [["a"], ["1"]]


def test_every_view_becomes_a_tab_with_json_safe_values(env, monkeypatch):
    monkeypatch.setenv("KPI_SOURCE", "snowflake")
    book = FakeBook(existing=["kpi_hotspots"])
    queries, connect_kwargs = [], {}
    monkeypatch.setattr(exp.gspread, "service_account", lambda filename: type("C", (), {"open_by_key": lambda self, k: book})())
    monkeypatch.setattr(exp.snowflake.connector, "connect",
                        lambda **kw: connect_kwargs.update(kw) or type("Con", (), {"close": lambda self: None})())

    def read_sql(sql, con):
        queries.append(sql)
        return pd.DataFrame({"D": [dt.date(2025, 7, 7)], "N": [Decimal("1.5")], "X": [float("nan")], "S": ["a"]})

    monkeypatch.setattr(exp.pd, "read_sql", read_sql)
    exp.main()

    assert queries == [f"SELECT * FROM {v}" for v in exp.VIEWS]
    assert connect_kwargs["password"] == "p" and connect_kwargs["database"] == "FLOOD_SENTINEL"
    assert book.tabs["kpi_hotspots"].cleared
    assert sorted(book.added) == sorted(v.split(".")[-1].lower() for v in exp.VIEWS if "HOTSPOTS" not in v)
    assert book.tabs["kpi_weekly_province"].data == [["D", "N", "X", "S"], ["2025-07-07", 1.5, "", "a"]]
