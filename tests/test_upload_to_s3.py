"""Tests for ingest/upload_to_s3.py against a fake S3 bucket (moto)."""
import hashlib

import pytest

from ingest import upload_to_s3 as u
from tests.helpers import BUCKET, s3_keys


@pytest.fixture
def folder(tmp_path):
    src = tmp_path / "idsr"
    (src / "csv").mkdir(parents=True)
    (src / "pdf").mkdir()
    (src / "csv" / "idsr_cases_2025_w30.csv").write_text("year\n2025\n")
    (src / "pdf" / "IDSR_2025_W30.pdf").write_bytes(b"%PDF-1")
    (src / "manifest.csv").write_text("year,epi_week\n2025,30\n")
    (src / "parse_issues.csv").write_text("year\n")
    (src / ".hidden").write_text("x")
    return src


def test_upload_keeps_layout_and_sets_sha256(s3, folder):
    res = u.upload_folder(folder, BUCKET, "idsr", s3=s3)
    assert res == {"uploaded": 4, "skipped": 0, "failed": 0, "withheld": 0}
    assert s3_keys(s3) == ["raw/idsr/csv/idsr_cases_2025_w30.csv", "raw/idsr/manifest.csv",
                           "raw/idsr/parse_issues.csv", "raw/idsr/pdf/IDSR_2025_W30.pdf"]
    head = s3.head_object(Bucket=BUCKET, Key="raw/idsr/pdf/IDSR_2025_W30.pdf")
    assert head["Metadata"]["sha256"] == hashlib.sha256(b"%PDF-1").hexdigest()
    assert head["ContentType"] == "application/pdf"


def test_skip_existing_uploads_only_changed_files(s3, folder):
    u.upload_folder(folder, BUCKET, "idsr", s3=s3, skip_existing=True)
    (folder / "manifest.csv").write_text("year,epi_week\n2025,30\n2025,31\n")
    res = u.upload_folder(folder, BUCKET, "idsr", s3=s3, skip_existing=True)
    assert res["uploaded"] == 1 and res["skipped"] == 3


def test_dry_run_uploads_nothing(s3, folder):
    res = u.upload_folder(folder, BUCKET, "idsr", s3=s3, dry_run=True)
    assert res["uploaded"] == 0 and s3_keys(s3) == []


def test_state_files_go_last_and_are_withheld_after_a_failure(s3, folder):
    """manifest.csv says which weeks are done. If a data file failed to upload, the
    manifest must not be uploaded, or the failed week would never be retried."""
    order = []
    real = s3.upload_file

    def flaky(path, bucket, key, **kw):
        order.append(key)
        if key.endswith(".pdf"):
            raise u.ClientError({"Error": {"Code": "500", "Message": "boom"}}, "PutObject")
        return real(path, bucket, key, **kw)

    s3.upload_file = flaky
    res = u.upload_folder(folder, BUCKET, "idsr", s3=s3)
    assert res["failed"] == 1 and res["withheld"] == 2
    assert "raw/idsr/manifest.csv" not in s3_keys(s3)
    assert order[-1].endswith(".pdf")         # data files were attempted before state files


def test_main_exit_codes(s3, folder, monkeypatch):
    assert u.main(["--src", str(folder), "--source", "idsr"]) == 0
    assert u.main(["--src", str(folder / "nope"), "--source", "idsr"]) == 1
    monkeypatch.delenv("S3_BUCKET")
    monkeypatch.setattr(u, "load_dotenv", lambda: None)
    assert u.main(["--src", str(folder), "--source", "idsr"]) == 1
