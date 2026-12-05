PY ?= python
# Backfill range: override for another study, e.g. make backfill YEARS="2025 2026"
YEARS ?= 2024 2025
WEEKS ?= 22 48

.PHONY: install install-dev test pakdata scrape backfill upload upload-idsr upload-pakdata weekly charts sheets docker

install:
	$(PY) -m pip install -r requirements.txt

install-dev:
	$(PY) -m pip install -r requirements-dev.txt

test:
	$(PY) -m pytest

# One-off: export the four pakdata datasets to data/raw/pakdata/*.csv
pakdata:
	$(PY) main.py pakdata --out data/raw/pakdata

# Download IDSR PDFs to data/raw/idsr/pdf/ and parsed CSVs to data/raw/idsr/csv/
# Only the newest bulletins; weeks already in the manifest are skipped.
scrape:
	$(PY) main.py scrape --out data/raw/idsr --latest 8

# One-off: the study window for YEARS and WEEKS (2024-2025 weeks 22-48: about 54 bulletins, ~10 min)
backfill:
	$(PY) main.py scrape --out data/raw/idsr --years $(YEARS) --weeks $(WEEKS)

upload-idsr:
	$(PY) main.py upload --src data/raw/idsr --source idsr --skip-existing

upload-pakdata:
	$(PY) main.py upload --src data/raw/pakdata --source pakdata

upload: upload-pakdata upload-idsr

# What the GitHub Action runs every Monday: restore state, scrape, upload, health checks
weekly:
	$(PY) main.py weekly

# EDA charts into eda/charts/
charts:
	$(PY) main.py charts

# Backup data source for Looker Studio: KPI views -> Google Sheet
sheets:
	$(PY) main.py sheets

docker:
	docker build -t flood-sentinel .
