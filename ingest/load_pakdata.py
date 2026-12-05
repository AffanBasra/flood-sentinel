"""Write the four pakdata datasets used by this project to CSV.

Output (default): data/raw/pakdata/<name>.csv

Uses the public pakdata loaders (load_pak_<name>().frame). If a loader is not
available, falls back to the CSV.gz file bundled inside the installed package
(pakdata/data/<name>.csv.gz) via importlib.resources.

Usage:
    python ingest/load_pakdata.py --out data/raw/pakdata
"""
from __future__ import annotations

import argparse
import logging
import sys
from importlib import resources
from pathlib import Path

import pandas as pd

log = logging.getLogger(__name__)

DATASETS = [
    "pak_census_districts",  # PBS Census 2023, district level (population_2023)
    "pak_weather",           # ERA5 daily weather, 16 cities, 2016-2025
    "pak_floods_2022",       # UNOSAT 2022 flood exposure by district (CC BY-SA 4.0)
    "pak_economy",           # World Bank WDI, national annual
]


def load_frame(name: str) -> pd.DataFrame:
    try:
        import pakdata

        loader = getattr(pakdata, f"load_{name}")
        return loader(as_frame=True).frame
    except (ImportError, AttributeError) as exc:
        log.warning("loader for %s not found (%s); reading bundled csv.gz", name, exc)
        path = resources.files("pakdata").joinpath("data", f"{name}.csv.gz")
        with resources.as_file(path) as p:
            return pd.read_csv(p, compression="gzip")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Export pakdata datasets to CSV")
    parser.add_argument("--out", default="data/raw/pakdata", help="output folder")
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    for name in DATASETS:
        df = load_frame(name)
        dest = out / f"{name}.csv"
        df.to_csv(dest, index=False)
        log.info("%s: %s rows x %d cols -> %s", name, f"{len(df):,}", df.shape[1], dest)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    sys.exit(main())
