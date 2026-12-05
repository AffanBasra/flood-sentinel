# CLAUDE.md

Guidance for Claude (and other coding agents) working in this repo.

## Working rules (after Andrej Karpathy)

Bias toward caution over speed. For trivial tasks, use judgment.

### 1. Think before coding
Don't assume. Don't hide confusion. Surface tradeoffs.
- State assumptions explicitly. If uncertain, ask.
- If there are several readings of a request, present them; don't pick silently.
- If a simpler approach exists, say so. Push back when warranted.
- If something is unclear, stop, name what is confusing, and ask.

### 2. Simplicity first
The minimum code that solves the problem. Nothing speculative.
- No features beyond what was asked.
- No abstractions for single-use code.
- No "flexibility" or "configurability" that wasn't requested.
- No error handling for impossible scenarios.
- If 200 lines could be 50, rewrite it.

### 3. Surgical changes
Touch only what you must. Clean up only your own mess.
- Don't "improve" adjacent code, comments or formatting.
- Don't refactor things that aren't broken.
- Match the existing style, even if you'd do it differently.
- If you notice unrelated dead code or bugs, mention them; don't fix them unasked.
- Remove imports, variables and functions that *your* change made unused; leave pre-existing dead code alone.
- Every changed line should trace directly to the request.

### 4. Goal-driven execution
Define success criteria. Loop until verified.
- Turn tasks into verifiable goals ("fix the bug" -> "write a test that reproduces it, then make it pass").
- For multi-step work, state a short plan with a check for each step.
- Strong success criteria let you work independently; weak ones ("make it work") need clarification first.

## Git workflow

- `main` is protected by convention: **never push directly to `main`** (the only exception was the initial commit).
- All work goes on a feature branch and is opened as a pull request. The maintainer reviews it; it merges only after review and green checks.
- Claude may create branches, commit, push the branch and open the PR. Claude never merges.
- **No AI attribution anywhere.** No `Co-Authored-By: Claude`, no "Generated with Claude Code" lines, no mention of AI agents in commit messages, PR titles/descriptions, code comments or docs.

## Project map

Pipeline: NIH IDSR PDFs + pakdata -> Python ingest -> S3 `raw/` -> Snowflake (`RAW` -> `STAGING` -> `ANALYTICS`) -> Looker Studio / Google Sheet. See `README.md` and `docs/architecture.md`.

- `main.py` is the single entry point (`python main.py <command>`); the Dockerfile wraps it.
- `ingest/` Python: scraper/parser, pakdata export, S3 upload, `weekly.py` (scheduled job + monitoring).
- `tests/` pytest suite; run `python -m pytest`. Write the failing test first, then the code.
- `snowflake/01..07_*.sql` run in order; all cleaning and modelling is SQL.
- `bi/` Looker Studio plan and the KPI -> Google Sheets export.
- `eda/` chart script and the small summary CSVs it reads.
- `docs/` architecture, KPI formulas, data dictionary, EDA write-up.

## Conventions that matter

- IDSR CSV contract (column names, no zero-filling of missing diseases) is defined in `docs/architecture.md`; Snowflake loads by column name, so don't rename columns.
- KPI view names are fixed (`bi/export_kpis_to_sheets.py` reads exactly five). Changing a KPI means updating `docs/kpis.md` and `docs/data_dictionary.md` too.
- Census 2023 district names are the standard. New spellings go in `STAGING.DISTRICT_NAME_OVERRIDE` and `data/reference/district_map.csv`; only true PDF extraction glitches go in `NAME_FIX` in the scraper.
- Study years and week windows live only in `STAGING.STUDY_CONFIG`; never hard-code a study year in SQL (a test enforces it). The only year literals allowed are the `DIM_WEEK` calendar range (2000-2099).
- Never commit secrets (`.env`, keys) or raw data (`data/raw/`, PDFs).
- Run scripts from the repo root (paths are relative), e.g. `make charts`.
