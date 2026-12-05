"""Tests for ingest/load_pakdata.py with a fake pakdata package."""
import sys
from types import SimpleNamespace

import pandas as pd

from ingest import load_pakdata


def test_exports_every_dataset_to_csv(tmp_path, monkeypatch):
    fake = SimpleNamespace(**{
        f"load_{name}": (lambda n: lambda as_frame=True: SimpleNamespace(frame=pd.DataFrame({"name": [n], "v": [1]})))(name)
        for name in load_pakdata.DATASETS})
    monkeypatch.setitem(sys.modules, "pakdata", fake)

    assert load_pakdata.main(["--out", str(tmp_path)]) == 0
    for name in load_pakdata.DATASETS:
        df = pd.read_csv(tmp_path / f"{name}.csv")
        assert df.to_dict("records") == [{"name": name, "v": 1}]
