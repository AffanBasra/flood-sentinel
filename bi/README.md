# Looker Studio report plan

## Connection

Looker Studio has no free built-in Athena connector, so the dashboard reads a Google Sheet:

- The `export-kpis-to-sheets` workflow (Mondays 09:17 UTC, or by hand) runs `python main.py sheets`, which copies the five Athena KPI views and `v_rain_vs_cases` into the Sheet, one tab per view, replaced on each run.
- Setup: create the Sheet and a Google service account, share the Sheet with the service account's email as Editor, and add the repo secrets `GOOGLE_SHEET_ID` and `GOOGLE_SERVICE_ACCOUNT_KEY` (the JSON key). The workflow skips itself until both are set.
- Connect Looker Studio to the Sheet with the Google Sheets connector.

Use one data source per tab. Do not join in Looker Studio; joins live in the Athena views.

## Pages

| Page | Source view(s) | Visuals | Filters |
|---|---|---|---|
| 1. Overview | `kpi_weekly_province`, `kpi_hotspots` | Scorecards: total cases study year vs baseline year (study window), % change, hotspot count. Bar: % change by disease | Province, disease |
| 2. Province trends, baseline vs study year | `kpi_weekly_province` | Line chart: ISO week on x, `cases_per_100k_reporting_pop` on y, one line per `period`. Shade the flood window | Province, disease |
| 3. District hotspots map | `kpi_district_change`, `kpi_hotspots` | Filled map or bubble map of `pct_change_flood` (district names need a geo field or lat/long; to be confirmed). Table: top 15 hotspots | Disease, province, `fully_reported` |
| 4. Rain vs cases | `v_rain_vs_cases` | Combo chart: weekly rain (bars) and cases (line) for a chosen district. Scatter: `rain_mm_sum_lag2` vs vector-borne cases | District, year |
| 5. Data quality | `kpi_reporting_completeness` | Heatmap table: province x week, `completeness_pct`. Notes box with caveats (suspected cases, Punjab not reporting, 2025 W46 missing, 2024 W47 partial, top-10 limit) | Year |

Every page footer: "Source: NIH Pakistan IDSR (suspected cases); PBS Census 2023; ERA5 via Open-Meteo / pakdata."
