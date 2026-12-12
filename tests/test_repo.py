"""Repo-level checks: licence, README, Docker, CI and the scheduled workflow."""
import re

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
    assert "pytest" in text and "docker build" in text and "cfn-lint" in text


def test_workflows_use_current_action_versions():
    """checkout/setup-python/upload-artifact below v7 run on the deprecated Node 20 runtime
    (or on an older major); keep every workflow on v7 or later."""
    old = []
    for wf in (ROOT / ".github" / "workflows").glob("*.yml"):
        for action, major in re.findall(r"uses:\s*(actions/[\w-]+)@v(\d+)", wf.read_text(encoding="utf-8")):
            if int(major) < 7:
                old.append(f"{wf.name}: {action}@v{major}")
    assert old == []


def test_dependabot_watches_actions_and_pip_monthly():
    cfg = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))
    assert cfg["version"] == 2
    updates = {u["package-ecosystem"]: u for u in cfg["updates"]}
    assert set(updates) == {"github-actions", "pip"}
    for u in updates.values():
        assert u["directory"] == "/" and u["schedule"]["interval"] == "monthly"
        assert u.get("groups"), "updates should arrive as one grouped PR per ecosystem"


def test_weekly_workflow_uses_the_entry_point():
    wf, text = _workflow("weekly_ingest.yml")
    assert "schedule" in wf["on"]
    assert "python main.py weekly" in text
    assert "|| echo" not in text                # state restore errors must not be swallowed


def test_reference_data_workflow_exports_and_uploads_pakdata():
    wf, text = _workflow("reference_data.yml")
    assert set(wf["on"]) == {"workflow_dispatch"}          # static data: run by hand
    assert "python main.py pakdata" in text
    assert "python main.py upload" in text and "--source pakdata" in text


def test_weekly_workflow_can_backfill_from_the_actions_tab():
    wf, text = _workflow("weekly_ingest.yml")
    inputs = wf["on"]["workflow_dispatch"]["inputs"]
    assert {"years", "weeks", "latest"} <= set(inputs)
    # inputs reach the shell through env vars, never pasted into the script (injection)
    assert "${{ inputs." not in "".join(s.get("run", "") for s in wf["jobs"]["ingest"]["steps"])


def test_athena_views_deploy_when_the_sql_changes_on_main():
    wf, text = _workflow("athena_views.yml")
    assert wf["on"]["push"] == {"branches": ["main"], "paths": ["athena/**"]}
    assert "workflow_dispatch" in wf["on"]
    assert "python main.py athena" in text


def test_sheets_export_runs_with_the_aws_secrets():
    wf, text = _workflow("export_sheets.yml")
    assert "secrets.AWS_ACCESS_KEY_ID" in text and "python main.py sheets" in text


def test_no_snowflake_left_in_the_code():
    """The project runs on AWS only; Snowflake was removed."""
    assert not (ROOT / "snowflake").exists()
    assert "snowflake" not in (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
    assert "SNOWFLAKE" not in (ROOT / ".env.example").read_text(encoding="utf-8")
