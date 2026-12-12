"""Tests for ingest/scrape_idsr.py: text helpers, table parsing, PDF parsing,
CSV writing, the bulletin index, downloads, and the incremental (CDC) scrape loop."""
import csv
from pathlib import Path
from types import SimpleNamespace

import pytest

from ingest import scrape_idsr as s
from tests.helpers import make_bulletin_pdf

HEADER = ["Districts", "Malaria", "AD (Non-\nCholera)", "Typhoid"]
LABELS = ["Malaria", "AD (Non- Cholera)", "Typhoid"]


# ---------------------------------------------------------------- text helpers
def test_clean_undoes_ligatures_and_whitespace():
    assert s.clean("AbboƩabad\n  District") == "Abbottabad District"
    assert s.clean(None) == ""


def test_hjoin_glues_words_broken_mid_word():
    assert s.hjoin("Malari", "a") == "Malaria"
    assert s.hjoin("AD", "(Non") == "AD (Non"
    assert s.hjoin("", "Typhoid") == "Typhoid"


def test_hclean_joins_multiline_header():
    assert s.hclean("AD (Non-\nCholera)") == "AD (Non- Cholera)"


def test_same_values():
    assert s.same_values(["10", "20", "30"], ["10", "20", "30"])
    assert s.same_values(["10", "20", "30"], ["10", "30"])          # subsequence
    assert not s.same_values(["0", "0", "0"], ["0", "0", "0"])      # all zero: chance match
    assert not s.same_values(["10", "20", "30", "40"], ["10"])      # too short
    assert not s.same_values(None, ["10"])


# ---------------------------------------------------------------- parse_table
def test_parse_table_basic_rows_and_total_stops():
    tb = [HEADER, ["Quetta", "120", "1,234", "NR"], ["Total", "1", "2", "3"], ["After", "9", "9", "9"]]
    rows, issues = s.parse_table(tb, "Balochistan")
    assert rows == [["Quetta", LABELS[0], "120"], ["Quetta", LABELS[1], "1,234"], ["Quetta", LABELS[2], "NR"]]
    assert issues == []


def test_parse_table_bracket_fragment_joins_district_above():
    tb = [HEADER, ["Kachhi", "1", "2", "3"], ["(Bolan)", None, None, None], ["Total", "1", "2", "3"]]
    rows, _ = s.parse_table(tb, "Balochistan")
    assert {r[0] for r in rows} == {"Kachhi (Bolan)"}


def test_parse_table_name_fragment_starts_next_district():
    tb = [HEADER, ["Quetta", "1", "2", "3"], ["Usta", None, None, None], [None, "5", "6", "7"]]
    rows, _ = s.parse_table(tb, "Balochistan")
    assert [r for r in rows if r[0] == "Usta"] == [["Usta", LABELS[0], "5"], ["Usta", LABELS[1], "6"],
                                                   ["Usta", LABELS[2], "7"]]


def test_parse_table_merged_cell_repeat_is_one_district():
    tb = [HEADER, ["Shaheed", "10", "20", "30"], ["Benazirabad", "10", "20", "30"]]
    rows, _ = s.parse_table(tb, "Sindh")
    assert len(rows) == 3 and {r[0] for r in rows} == {"Shaheed Benazirabad"}


def test_parse_table_aligns_values_around_empty_cell():
    tb = [HEADER, ["Quetta", "1", "2", "3"], ["Dadu", "5", None, "7"]]
    rows, _ = s.parse_table(tb, "Sindh")
    assert [r for r in rows if r[0] == "Dadu"] == [["Dadu", LABELS[0], "5"], ["Dadu", LABELS[2], "7"]]


def test_parse_table_values_without_name_is_an_issue():
    tb = [HEADER, ["Quetta", "1", "2", "3"], [None, "5", "6", "7"]]
    _, issues = s.parse_table(tb, "Sindh")
    assert issues == [("Sindh", "5", "row without district name")]


def test_parse_table_skips_compliance_and_non_district_tables():
    compliance = [["Districts", "Sites reported", "Compliance"], ["Dadu", "5", "100"], ["Badin", "4", "90"]]
    assert s.parse_table(compliance, "Sindh") == ([], [])
    other = [["Week", "Cases", "Deaths"], ["30", "5", "1"], ["31", "6", "2"]]
    assert s.parse_table(other, "Sindh") == ([], [])
    assert s.parse_table([HEADER], "Sindh") == ([], [])


# ---------------------------------------------------------------- table_from_words
def test_table_from_words_rebuilds_columns_from_positions():
    def w(x0, x1, y, text):
        return (x0, y, x1, y + 8, text, 0, 0, 0)

    words = [w(0, 40, 10, "District"), w(100, 140, 10, "Malaria"), w(170, 200, 10, "AD"),
             w(220, 260, 10, "Typhoid"),
             w(0, 30, 30, "Quetta"), w(125, 140, 30, "12"), w(185, 200, 30, "300"), w(250, 260, 30, "3"),
             w(0, 25, 50, "Dadu"), w(132, 140, 50, "4"), w(188, 200, 50, "56"), w(252, 260, 50, "7")]
    page = SimpleNamespace(get_text=lambda *a, **k: words)
    assert s.table_from_words(page, None) == [["District", "Malaria", "AD", "Typhoid"],
                                              ["Quetta", "12", "300", "3"],
                                              ["Dadu", "4", "56", "7"]]


# ---------------------------------------------------------------- parse_pdf
def test_parse_pdf_reads_province_and_table(tmp_path):
    pdf = make_bulletin_pdf(tmp_path / "b.pdf", province="KP")
    rows, issues = s.parse_pdf(pdf)
    assert issues == []
    assert ["KP", "Dadu", "Malaria", "120"] in rows
    assert ["KP", "Hyderabad", "Typhoid", "7"] in rows
    assert len(rows) == 6


def test_parse_pdf_does_not_find_ict_inside_district(tmp_path):
    """Review finding: an upper-case 'DISTRICT' heading with no province matched 'ICT'
    as a substring, so the page was silently labelled ICT instead of warned about."""
    pdf = make_bulletin_pdf(tmp_path / "b.pdf", title="TABLE 3: DISTRICT WISE DISTRIBUTION OF CASES")
    rows, _ = s.parse_pdf(pdf)
    assert rows and {r[0] for r in rows} == {"?"}


# ---------------------------------------------------------------- write_week_csv
def test_write_week_csv_applies_contract(tmp_path):
    rows = [["Sindh", "Thatat", "Malaria", "1,200"],      # NAME_FIX -> Thatta, comma stripped
            ["Sindh", "Sindh Labs", "Malaria", "5"],      # NAME_DROP
            ["Sindh", "Dadu", "Malaria", "NR"],           # not reported: never a zero
            ["Sindh", "Dadu", "Typhoid", "3"],
            ["Sindh", "Dadu", "Typhoid", "4"]]            # same cell twice, different value
    path, n, conflicts = s.write_week_csv(rows, 2025, 7, "IDSR_2025_W07.pdf", tmp_path)
    assert path.name == "idsr_cases_2025_w07.csv"
    with open(path, newline="", encoding="utf-8") as f:
        got = list(csv.reader(f))
    assert got[0] == ["year", "epi_week", "province", "district", "disease", "cases", "source_pdf"]
    assert got[1:] == [["2025", "7", "Sindh", "Thatta", "Malaria", "1200", "IDSR_2025_W07.pdf"],
                       ["2025", "7", "Sindh", "Dadu", "Typhoid", "3", "IDSR_2025_W07.pdf"]]
    assert n == 2
    assert conflicts == [("Sindh", "Dadu", "duplicate with different value: 3 vs 4 (Typhoid)")]


def test_name_fixes_apply_only_in_their_province(tmp_path):
    """Review finding: 'Shaheed' is a Sindh fragment (Shaheed Benazirabad); in another
    province it must stay as printed, so the unmatched-names view flags it instead of mislabelling it."""
    rows = [["Sindh", "Shaheed", "Malaria", "1"], ["Balochistan", "Shaheed", "Malaria", "2"]]
    path, _, _ = s.write_week_csv(rows, 2025, 1, "x.pdf", tmp_path)
    with open(path, newline="", encoding="utf-8") as f:
        got = [r[2:4] for r in list(csv.reader(f))[1:]]
    assert got == [["Sindh", "Shaheed Benazirabad"], ["Balochistan", "Shaheed"]]


# ---------------------------------------------------------------- index + download
def test_list_bulletins_parses_index(monkeypatch):
    html = ("<li><a href='/phb/files/IDSR Week 30 (2025).pdf?v=1' title='Download IDSR Week 30 (2025)'>x</a></li>"
            "<li><a href='https://x.org/a.pdf' title='Download Week 2 (2024)'>y</a></li>"
            "<li><a href='/b.pdf' title='Download Annual report'>z</a></li>")
    monkeypatch.setattr(s.requests, "get", lambda *a, **k: SimpleNamespace(text=html))
    assert s.list_bulletins() == [
        {"year": 2025, "week": 30, "url": "https://www.nih.org.pk/phb/files/IDSR%20Week%2030%20(2025).pdf"},
        {"year": 2024, "week": 2, "url": "https://x.org/a.pdf"}]


def test_download_saves_pdf_and_rejects_non_pdf(tmp_path, monkeypatch):
    item = {"year": 2025, "week": 3, "url": "u"}
    monkeypatch.setattr(s.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, content=b"<html>"))
    assert s.download(item, tmp_path) is None
    monkeypatch.setattr(s.requests, "get", lambda *a, **k: SimpleNamespace(status_code=200, content=b"%PDF-1"))
    path = s.download(item, tmp_path)
    assert path.name == "IDSR_2025_W03.pdf" and path.read_bytes() == b"%PDF-1"


def test_download_retries_on_network_error(tmp_path, monkeypatch):
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) < 3:
            raise s.requests.ConnectionError("boom")
        return SimpleNamespace(status_code=200, content=b"%PDF-1")

    monkeypatch.setattr(s.requests, "get", flaky)
    monkeypatch.setattr(s.time, "sleep", lambda _: None)
    assert s.download({"year": 2025, "week": 4, "url": "u"}, tmp_path) is not None
    assert len(calls) == 3


def test_download_retries_server_errors_but_not_404(tmp_path, monkeypatch):
    """Review finding: a 503 from the NIH site gave up at once instead of retrying."""
    monkeypatch.setattr(s.time, "sleep", lambda _: None)
    responses = [SimpleNamespace(status_code=503, content=b""), SimpleNamespace(status_code=200, content=b"%PDF-1")]
    monkeypatch.setattr(s.requests, "get", lambda *a, **k: responses.pop(0))
    assert s.download({"year": 2025, "week": 5, "url": "u"}, tmp_path) is not None

    calls = []

    def not_found(*a, **k):
        calls.append(1)
        return SimpleNamespace(status_code=404, content=b"")

    monkeypatch.setattr(s.requests, "get", not_found)
    assert s.download({"year": 2025, "week": 6, "url": "u"}, tmp_path) is None
    assert len(calls) == 1


# ---------------------------------------------------------------- scrape loop (incremental / CDC)
@pytest.fixture
def fake_site(monkeypatch):
    """Two bulletins on the index; download writes a stub, parse returns rows unless told otherwise."""
    site = SimpleNamespace(
        items=[{"year": 2025, "week": 30, "url": "u30"}, {"year": 2025, "week": 31, "url": "u31"}],
        empty=set(), missing=set(), downloads=[])

    def download(item, pdf_dir):
        site.downloads.append((item["year"], item["week"]))
        if (item["year"], item["week"]) in site.missing:
            return None
        p = Path(pdf_dir) / f"IDSR_{item['year']}_W{item['week']:02d}.pdf"
        p.write_bytes(b"%PDF-stub")
        return p

    def parse_pdf(path):
        week = int(path.stem.split("_W")[1])
        if (2025, week) in site.empty:
            return [], []
        return [["Sindh", "Dadu", "Malaria", "10"], ["Sindh", "Dadu", "Typhoid", "2"]], []

    monkeypatch.setattr(s, "list_bulletins", lambda: list(site.items))
    monkeypatch.setattr(s, "download", download)
    monkeypatch.setattr(s, "parse_pdf", parse_pdf)
    return site


def test_scrape_writes_csvs_and_manifest(tmp_path, fake_site):
    summary = s.scrape(tmp_path)
    assert summary["new"] == 2
    assert [w["status"] for w in summary["weeks"]] == ["ok", "ok"]
    assert sorted(p.name for p in (tmp_path / "csv").iterdir()) == ["idsr_cases_2025_w30.csv",
                                                                     "idsr_cases_2025_w31.csv"]
    assert set(s.read_manifest(tmp_path / "manifest.csv")) == {(2025, 30), (2025, 31)}
    assert summary["latest_week"] == "2025-W31"


def test_scrape_is_incremental_second_run_does_nothing(tmp_path, fake_site):
    s.scrape(tmp_path)
    fake_site.downloads.clear()
    summary = s.scrape(tmp_path)
    assert summary["new"] == 0
    assert fake_site.downloads == []          # nothing downloaded or re-parsed


def test_scrape_picks_up_only_new_week(tmp_path, fake_site):
    s.scrape(tmp_path)
    fake_site.items.append({"year": 2025, "week": 32, "url": "u32"})
    fake_site.downloads.clear()
    summary = s.scrape(tmp_path)
    assert summary["new"] == 1 and fake_site.downloads == [(2025, 32)]


def test_scrape_force_reparses(tmp_path, fake_site):
    s.scrape(tmp_path)
    assert s.scrape(tmp_path, force=True)["new"] == 2


def test_scrape_latest_and_filters(tmp_path, fake_site):
    fake_site.items.append({"year": 2024, "week": 30, "url": "x"})
    assert s.scrape(tmp_path, latest=1)["selected"] == 1
    assert s.scrape(tmp_path / "b", years=[2024])["selected"] == 1
    assert s.scrape(tmp_path / "c", weeks=(31, 31))["selected"] == 1


def test_scrape_empty_parse_is_not_marked_done(tmp_path, fake_site):
    """A bulletin that parses to 0 rows (layout change) must be retried next run, not
    recorded in the manifest as done."""
    fake_site.empty.add((2025, 31))
    summary = s.scrape(tmp_path)
    assert [w["status"] for w in summary["weeks"]] == ["ok", "empty"]
    assert set(s.read_manifest(tmp_path / "manifest.csv")) == {(2025, 30)}
    fake_site.empty.clear()
    fake_site.downloads.clear()
    s.scrape(tmp_path)
    assert fake_site.downloads == [(2025, 31)]


def test_scrape_download_failure_is_reported_and_retried(tmp_path, fake_site):
    fake_site.missing.add((2025, 31))
    summary = s.scrape(tmp_path)
    assert [w["status"] for w in summary["weeks"]] == ["ok", "download_failed"]
    assert (2025, 31) not in s.read_manifest(tmp_path / "manifest.csv")


def test_scrape_writes_state_files_as_utf8(tmp_path, fake_site, monkeypatch):
    """Review finding: manifest and parse_issues used the platform encoding (cp1252 on
    Windows), so a district name with a non-cp1252 glyph crashed the scrape."""
    monkeypatch.setattr(s, "parse_pdf", lambda p: ([["Sindh", "Dadu", "Malaria", "1"]],
                                                   [("Sindh", "Qila‐Abdullah", "x")]))
    s.scrape(tmp_path)
    assert "Qila‐Abdullah" in (tmp_path / "parse_issues.csv").read_text(encoding="utf-8")
    assert set(s.read_manifest(tmp_path / "manifest.csv")) == {(2025, 30), (2025, 31)}


def test_scrape_fails_loudly_when_index_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(s, "list_bulletins", lambda: [])
    with pytest.raises(RuntimeError, match="no bulletins"):
        s.scrape(tmp_path)


def test_main_accepts_argv(tmp_path, fake_site):
    assert s.main(["--out", str(tmp_path), "--latest", "1"]) == 0
    assert (tmp_path / "csv" / "idsr_cases_2025_w31.csv").exists()
