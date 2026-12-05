"""Tests for ingest/weekly.py: the scheduled job (restore state -> scrape -> upload ->
health checks -> run summary). S3 is faked with moto; the NIH site is faked."""
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError

from ingest import scrape_idsr, weekly
from tests.helpers import BUCKET, s3_keys

TODAY = date(2025, 8, 10)  # ISO week 32


@pytest.fixture
def site(monkeypatch):
    site = SimpleNamespace(items=[{"year": 2025, "week": 30, "url": "u"}, {"year": 2025, "week": 31, "url": "u"}],
                           empty=set(), downloads=[])

    def download(item, pdf_dir):
        site.downloads.append(item["week"])
        p = Path(pdf_dir) / f"IDSR_{item['year']}_W{item['week']:02d}.pdf"
        p.write_bytes(b"%PDF-" + str(item["week"]).encode())
        return p

    def parse_pdf(path):
        if int(path.stem.split("_W")[1]) in site.empty:
            return [], []
        return [["Sindh", "Dadu", "Malaria", "10"]], []

    monkeypatch.setattr(scrape_idsr, "list_bulletins", lambda: list(site.items))
    monkeypatch.setattr(scrape_idsr, "download", download)
    monkeypatch.setattr(scrape_idsr, "parse_pdf", parse_pdf)
    return site


# ---------------------------------------------------------------- restore_state
def test_restore_state_when_nothing_in_s3_yet(s3, tmp_path):
    assert weekly.restore_state(s3, BUCKET, tmp_path) == []
    assert not (tmp_path / "manifest.csv").exists()


def test_restore_state_downloads_existing_files(s3, tmp_path):
    s3.put_object(Bucket=BUCKET, Key="raw/idsr/manifest.csv", Body=b"year,epi_week\n")
    assert weekly.restore_state(s3, BUCKET, tmp_path) == ["manifest.csv"]
    assert (tmp_path / "manifest.csv").read_text() == "year,epi_week\n"


def test_restore_state_raises_on_real_errors(tmp_path):
    """Access denied or network errors must stop the run. Treating them as 'no manifest'
    would re-scrape the latest weeks and overwrite the manifest in S3 with a short one."""
    class Denied:
        def list_objects_v2(self, *a, **k):
            raise ClientError({"Error": {"Code": "AccessDenied", "Message": "Forbidden"}}, "ListObjectsV2")

        def download_file(self, *a, **k):
            raise ClientError({"Error": {"Code": "403", "Message": "Forbidden"}}, "HeadObject")

    with pytest.raises(ClientError):
        weekly.restore_state(Denied(), BUCKET, tmp_path)


# ---------------------------------------------------------------- check_health
def _scraped(latest="2025-W31", statuses=("ok",)):
    return {"latest_week": latest, "weeks": [{"year": 2025, "week": 30 + i, "status": st, "rows": 1}
                                             for i, st in enumerate(statuses)]}


OK_UPLOAD = {"uploaded": 1, "skipped": 0, "failed": 0, "withheld": 0}


def test_check_health_ok():
    assert weekly.check_health(_scraped(), OK_UPLOAD, TODAY) == ([], [])


def test_check_health_flags_problems_and_warnings():
    problems, warnings = weekly.check_health(
        _scraped(statuses=("ok", "empty", "download_failed")),
        {"uploaded": 0, "skipped": 0, "failed": 2, "withheld": 2}, TODAY)
    assert any("0 rows" in p and "2025-W31" in p for p in problems)
    assert any("upload" in p for p in problems)
    assert any("download" in w and "2025-W32" in w for w in warnings)


def test_weeks_behind_handles_week_53():
    """Review finding: date.fromisocalendar raised for week 53 of a 52-week year."""
    assert weekly.weeks_behind("2025-W31", TODAY) == 1
    assert weekly.weeks_behind("2025-W53", date(2026, 1, 10)) == 1


def test_check_health_flags_stale_data():
    problems, _ = weekly.check_health(_scraped(latest="2025-W20"), OK_UPLOAD, TODAY, stale_weeks=4)
    assert any("stale" in p for p in problems)
    problems, _ = weekly.check_health(_scraped(latest=None), OK_UPLOAD, TODAY)
    assert any("no bulletins" in p for p in problems)


# ---------------------------------------------------------------- run (end to end)
def test_run_uploads_data_and_writes_summary(s3, site, tmp_path, monkeypatch):
    step = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step))
    out = tmp_path / "run1"
    assert weekly.run(out, latest=8, today=TODAY, s3=s3) == 0

    keys = s3_keys(s3)
    assert "raw/idsr/csv/idsr_cases_2025_w31.csv" in keys
    assert "raw/idsr/manifest.csv" in keys
    runs = [k for k in keys if k.startswith("raw/idsr/runs/")]
    assert len(runs) == 1
    summary = json.loads(s3.get_object(Bucket=BUCKET, Key=runs[0])["Body"].read())
    assert summary["status"] == "ok"
    assert summary["scrape"]["new"] == 2
    assert summary["upload"]["failed"] == 0
    assert "duration_s" in summary
    assert "2025-W31" in step.read_text()


def test_run_on_fresh_runner_is_idempotent(s3, site, tmp_path):
    """Second Monday, empty runner: state comes back from S3, nothing is re-downloaded,
    re-parsed or re-uploaded (only the new run summary is written)."""
    weekly.run(tmp_path / "run1", today=TODAY, s3=s3)
    before = {k for k in s3_keys(s3) if "/runs/" not in k}
    site.downloads.clear()

    assert weekly.run(tmp_path / "run2", today=TODAY, s3=s3) == 0
    assert site.downloads == []
    assert {k for k in s3_keys(s3) if "/runs/" not in k} == before
    summary = json.loads((next((tmp_path / "run2" / "runs").glob("*.json"))).read_text())
    assert summary["scrape"]["new"] == 0 and summary["upload"]["uploaded"] == 0


def test_run_fails_when_a_bulletin_parses_to_nothing(s3, site, tmp_path):
    site.empty.add(31)
    assert weekly.run(tmp_path / "r", today=TODAY, s3=s3) == 1
    manifest = s3.get_object(Bucket=BUCKET, Key="raw/idsr/manifest.csv")["Body"].read().decode()
    assert "2025,31" not in manifest


def test_run_still_reports_when_summary_upload_fails(s3, site, tmp_path, monkeypatch):
    """Review finding: a failed summary upload raised before the problems and the job
    summary were written, so the owner got a traceback instead of a diagnosis."""
    step = tmp_path / "step.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(step))
    real = s3.upload_file

    def flaky(path, bucket, key, **kw):
        if "/runs/" in key:
            raise ClientError({"Error": {"Code": "500", "Message": "boom"}}, "PutObject")
        return real(path, bucket, key, **kw)

    s3.upload_file = flaky
    assert weekly.run(tmp_path / "r", today=TODAY, s3=s3) == 1
    assert "run summary" in step.read_text()


def test_main_passes_backfill_range_and_stale_default(monkeypatch, tmp_path):
    """Backfill runs through the same job (state restore first), and the default stale
    limit allows for NIH publishing about 5 weeks behind."""
    seen = {}
    monkeypatch.setattr(weekly, "load_dotenv", lambda: None)
    monkeypatch.setenv("S3_BUCKET", BUCKET)
    monkeypatch.setattr(weekly, "run", lambda out, **kw: seen.update(kw) or 0)
    assert weekly.main(["--out", str(tmp_path), "--years", "2024", "2025", "--weeks", "22", "48",
                        "--latest", "0"]) == 0
    assert seen == {"latest": 0, "stale_weeks": 8, "years": [2024, 2025], "weeks": [22, 48]}


def test_run_backfills_a_year_and_week_range(s3, site, tmp_path):
    site.items.append({"year": 2024, "week": 30, "url": "u"})
    assert weekly.run(tmp_path / "r", latest=0, years=[2024], weeks=[22, 48], today=TODAY, s3=s3) == 0
    assert site.downloads == [30]
    assert "raw/idsr/csv/idsr_cases_2024_w30.csv" in s3_keys(s3)


def test_main_requires_bucket(monkeypatch, tmp_path):
    monkeypatch.delenv("S3_BUCKET", raising=False)
    monkeypatch.setattr(weekly, "load_dotenv", lambda: None)
    assert weekly.main(["--out", str(tmp_path)]) == 1
