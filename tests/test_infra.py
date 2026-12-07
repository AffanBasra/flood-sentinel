"""Checks on infra/lake.yaml, the CloudFormation stack for the Athena lake."""
import yaml

from infra import lake_transform as lt
from tests.helpers import ROOT

TEMPLATE = ROOT / "infra" / "lake.yaml"


class _CfnLoader(yaml.SafeLoader):
    """Reads CloudFormation short tags (!Ref, !Sub, !GetAtt ...) as plain values."""


_CfnLoader.add_multi_constructor("!", lambda loader, suffix, node: (
    loader.construct_scalar(node) if isinstance(node, yaml.ScalarNode)
    else loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode)
    else loader.construct_mapping(node)))


def _resources():
    return yaml.load(TEMPLATE.read_text(encoding="utf-8"), Loader=_CfnLoader)["Resources"]


def _of_type(kind):
    return [r for r in _resources().values() if r["Type"] == kind]


def test_lambda_inline_code_is_the_tested_module():
    """The Lambda ships inline (deployable from the console, no packaging step). Its code
    must be exactly infra/lake_transform.py, and inline code is capped at 4096 bytes."""
    (fn,) = _of_type("AWS::Lambda::Function")
    inline = fn["Properties"]["Code"]["ZipFile"]
    source = (ROOT / "infra" / "lake_transform.py").read_text(encoding="utf-8")
    assert inline.strip() == source.strip()
    assert len(source.encode()) < 4096


def _tables():
    return {r["Properties"]["TableInput"]["Name"]: r["Properties"]["TableInput"]
            for r in _of_type("AWS::Glue::Table")}


def test_reference_tables_match_the_parquet_files():
    tables = _tables()
    for name, columns in lt.REF.items():
        t = tables[name]
        assert [c["Name"] for c in t["StorageDescriptor"]["Columns"]] == columns
        assert {c["Type"] for c in t["StorageDescriptor"]["Columns"]} == {"string"}
        assert t["StorageDescriptor"]["Location"].endswith(f"/curated/{name}/")


def test_glue_table_matches_the_parquet_files():
    t = _tables()["idsr_cases"]
    assert [c["Name"] for c in t["StorageDescriptor"]["Columns"]] == lt.COLUMNS
    assert [c["Name"] for c in t["PartitionKeys"]] == ["year", "epi_week"]
    params = t["Parameters"]
    assert params["projection.enabled"] == "true"          # no crawler, no partition repair
    # Athena checks every projected year x week location on an unfiltered query, so a
    # 100-year range made each KPI query take 25-40 s. Keep it to about 20 years.
    first, last = (int(y) for y in params["projection.year.range"].split(","))
    assert first <= 2024 and last >= 2030 and last - first < 20
    assert "year=${year}/epi_week=${epi_week}" in params["storage.location.template"].replace("!", "")


def test_athena_workgroup_caps_bytes_scanned():
    (wg,) = _of_type("AWS::Athena::WorkGroup")
    cfg = wg["Properties"]["WorkGroupConfiguration"]
    assert cfg["EnforceWorkGroupConfiguration"] is True
    assert cfg["BytesScannedCutoffPerQuery"] <= 1024 ** 3


def test_new_csvs_trigger_the_lambda_and_errors_alarm():
    (rule,) = _of_type("AWS::Events::Rule")
    pattern = rule["Properties"]["EventPattern"]
    assert pattern["detail-type"] == ["Object Created"]
    assert pattern["detail"]["object"]["key"] == [{"prefix": p} for p in lt.SRC]
    (alarm,) = _of_type("AWS::CloudWatch::Alarm")
    assert alarm["Properties"]["MetricName"] == "Errors"
    (log_group,) = _of_type("AWS::Logs::LogGroup")
    assert log_group["Properties"]["RetentionInDays"] <= 30


def test_athena_access_policy_is_scoped_and_optional():
    """The GitHub user gets Athena rights only for this workgroup, catalog database and
    the bucket's curated/ and athena-results/ prefixes; no user name, no attachment."""
    (policy,) = _of_type("AWS::IAM::ManagedPolicy")
    props = policy["Properties"]
    assert props["Users"][0] == "HasGitHubUser"                 # !If [HasGitHubUser, ...]
    statements = props["PolicyDocument"]["Statement"]
    athena = next(s for s in statements if "athena:StartQueryExecution" in s["Action"])
    assert "workgroup/${WorkGroup}" in str(athena["Resource"])
    resources = str([s["Resource"] for s in statements])
    assert "raw/" not in resources and "s3:DeleteObject" not in str(statements)
