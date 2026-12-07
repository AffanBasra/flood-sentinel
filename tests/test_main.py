"""Tests for main.py, the single entry point (python main.py <command> [args])."""
import logging
import shutil
import subprocess
import sys

import pytest

import main
from tests.helpers import ROOT


def test_help_lists_every_command(capsys):
    with pytest.raises(SystemExit) as e:
        main.main(["--help"])
    assert e.value.code == 0
    out = capsys.readouterr().out
    for cmd in ["pakdata", "scrape", "upload", "weekly", "charts", "sheets", "athena"]:
        assert cmd in out


def test_unknown_command_is_rejected():
    with pytest.raises(SystemExit) as e:
        main.main(["nope"])
    assert e.value.code == 2


@pytest.mark.parametrize("command,module,attr", [
    ("scrape", "ingest.scrape_idsr", "main"),
    ("upload", "ingest.upload_to_s3", "main"),
    ("pakdata", "ingest.load_pakdata", "main"),
    ("weekly", "ingest.weekly", "main"),
    ("athena", "athena.run", "main"),
])
def test_commands_dispatch_with_their_args(monkeypatch, command, module, attr):
    mod = __import__(module, fromlist=[attr])
    seen = {}

    def fake(argv=None):
        seen["argv"] = argv
        return 0

    monkeypatch.setattr(mod, attr, fake)
    assert main.main([command, "--out", "x"]) == 0
    assert seen["argv"] == ["--out", "x"]


def test_exit_code_is_passed_through(monkeypatch):
    from ingest import weekly
    monkeypatch.setattr(weekly, "main", lambda argv=None: 1)
    assert main.main(["weekly"]) == 1


def test_log_level_option(monkeypatch):
    from ingest import weekly
    monkeypatch.setattr(weekly, "main", lambda argv=None: 0)
    main.main(["--log-level", "DEBUG", "weekly"])
    assert logging.getLogger().level == logging.DEBUG
    main.main(["weekly"])
    assert logging.getLogger().level == logging.INFO


@pytest.mark.parametrize("command", ["charts", "sheets"])
def test_option_less_commands_show_help_instead_of_running(monkeypatch, command):
    """Review finding: `sheets --help` ran the export and overwrote the Google Sheet."""
    from bi import export_kpis_to_sheets
    monkeypatch.setattr(export_kpis_to_sheets, "main", lambda: pytest.fail("export ran"))
    monkeypatch.setattr(main.runpy, "run_path", lambda *a, **k: pytest.fail("charts ran"))
    with pytest.raises(SystemExit) as e:
        main.main([command, "--help"])
    assert e.value.code == 0
    with pytest.raises(SystemExit) as e:
        main.main([command, "--bogus"])
    assert e.value.code == 2


def test_cli_runs_as_a_script():
    r = subprocess.run([sys.executable, str(ROOT / "main.py"), "--help"], capture_output=True, text=True)
    assert r.returncode == 0 and "weekly" in r.stdout


def test_charts_command_builds_all_charts(tmp_path):
    shutil.copytree(ROOT / "eda" / "data", tmp_path / "eda" / "data")
    r = subprocess.run([sys.executable, str(ROOT / "main.py"), "charts"], cwd=tmp_path,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr
    assert sorted(p.name for p in (tmp_path / "eda" / "charts").glob("*.png")) == [
        "01_weekly_by_province.png", "02_district_change_diarrhoea.png", "03_district_change_malaria.png",
        "04_rainfall_by_city.png", "05_reporting_completeness.png"]
