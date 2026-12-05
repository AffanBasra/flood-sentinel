"""Repo-level checks: licence, README, Docker, CI and the scheduled workflow."""
import yaml

from tests.helpers import ROOT


def test_mit_licence():
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert text.startswith("MIT License") and "AffanBasra" in text


def test_readme_has_no_team_section():
    assert "## Team" not in (ROOT / "README.md").read_text(encoding="utf-8")


def test_dockerfile_runs_the_entry_point():
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert 'ENTRYPOINT ["python", "main.py"]' in text
    assert "USER " in text                      # not root
    ignore = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in [".env", ".git", "data/raw"]:
        assert pattern in ignore


def _workflow(name):
    wf = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8"))
    wf["on"] = wf.pop(True, wf.get("on"))     # YAML 1.1 reads the key `on` as True
    return wf, (ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")


def test_ci_runs_tests_and_docker_build_on_pull_requests():
    wf, text = _workflow("ci.yml")
    assert "pull_request" in wf["on"]
    assert "pytest" in text and "docker build" in text


def test_weekly_workflow_uses_the_entry_point():
    wf, text = _workflow("weekly_ingest.yml")
    assert "schedule" in wf["on"]
    assert "python main.py weekly" in text
    assert "|| echo" not in text                # state restore errors must not be swallowed
