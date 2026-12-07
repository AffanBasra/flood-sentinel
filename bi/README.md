# Looker Studio report plan

## Connection

- **First choice:** Looker Studio's Snowflake connector, pointed at `FLOOD_SENTINEL.ANALYTICS`, using a read-only role and the `FLOOD_WH` warehouse. Each dashboard refresh wakes the warehouse, so set data freshness to 12 hours or more.
- **Fallback:** the `export-kpis-to-sheets` workflow copies the five KPI views to a Google Sheet every Monday, from Athena (default, `athena/03_kpi_views.sql`) or Snowflake (repo variable `KPI_SOURCE=snowflake`). Both have the same columns. Connect Looker Studio to the Sheet; it keeps working after the Snowflake trial ends.

Use one data source per KPI view. Do not join in Looker Studio; joins live in Snowflake.

## Pages

| Page | Source view(s) | Visuals | Filters |
|---|---|---|---|
| 1. Overview | `KPI_WEEKLY_PROVINCE`, `KPI_HOTSPOTS` | Scorecards: total cases study year vs baseline year (study window), % change, hotspot count. Bar: % change by disease | Province, disease |
| 2. Province trends, baseline vs study year | `KPI_WEEKLY_PROVINCE` | Line chart: ISO week on x, `CASES_PER_100K_REPORTING_POP` on y, one line per `PERIOD`. Shade the flood window | Province, disease |
| 3. District hotspots map | `KPI_DISTRICT_CHANGE`, `KPI_HOTSPOTS` | Filled map or bubble map of `PCT_CHANGE_FLOOD` (district names need a geo field or lat/long; to be confirmed). Table: top 15 hotspots | Disease, province, `FULLY_REPORTED` |
| 4. Rain vs cases | `V_RAIN_VS_CASES` | Combo chart: weekly rain (bars) and cases (line) for a chosen district. Scatter: `RAIN_MM_SUM_LAG2` vs vector-borne cases | District, year |
| 5. Data quality | `KPI_REPORTING_COMPLETENESS` | Heatmap table: province x week, `COMPLETENESS_PCT`. Notes box with caveats (suspected cases, Punjab not reporting, 2025 W46 missing, 2024 W47 partial, top-10 limit) | Year |

Every page footer: "Source: NIH Pakistan IDSR (suspected cases); PBS Census 2023; ERA5 via Open-Meteo / pakdata."
