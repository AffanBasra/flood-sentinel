# KPI definitions

Years and windows come from `STAGING.STUDY_CONFIG` (`snowflake/04_staging.sql`). Defaults: study (flood) year 2025, baseline 2024, study window ISO weeks 22 to 48, pre-flood window 22 to 27, flood window 28 to 40. To study another year, change that one row and rebuild the marts. Provinces: Sindh, KP, Balochistan.

In the formulas, `flood_S` / `flood_B` are the flood-window averages for the study and baseline years, and `pre_S` / `pre_B` the pre-flood ones.

Notation: `c(d,w,x)` = suspected cases in district d, week w, disease x. `R(p,w)` = set of districts in province p that reported in week w (any disease with a number). `pop(d)` = Census 2023 population (NULL for Hub and Usta Muhammad, which have no census row).

All KPI views are in `ANALYTICS`. Names are fixed because `bi/export_kpis_to_sheets.py` reads exactly these five: `KPI_WEEKLY_PROVINCE`, `KPI_DISTRICT_CHANGE`, `KPI_HOTSPOTS`, `KPI_PEAK_WEEK`, `KPI_REPORTING_COMPLETENESS`.

| # | KPI | Formula | View.column |
|---|---|---|---|
| 1 | Weekly cases by province | `sum over d in p of c(d,w,x)` | `KPI_WEEKLY_PROVINCE.CASES` |
| 1a | Cases per reporting district | `cases / count(R(p,w))` | `KPI_WEEKLY_PROVINCE.CASES_PER_REPORTING_DISTRICT` |
| 1b | Rate per 100k reporting population | `cases in census districts / sum over d in R(p,w) of pop(d) * 100000` | `KPI_WEEKLY_PROVINCE.CASES_PER_100K_REPORTING_POP` |
| 2 | District average weekly cases | `avg(d,x,y,window) = sum over w in window of c(d,w,x) / weeks d reported in that window and year` | `KPI_DISTRICT_CHANGE.AVG_WEEKLY_FLOOD_BASELINE/STUDY`, `AVG_WEEKLY_PRE_BASELINE/STUDY` |
| 2a | Absolute change, flood window | `flood_S - flood_B` | `ABS_CHANGE_FLOOD` |
| 2b | Percent change, flood window | `(flood_S - flood_B) / flood_B * 100` | `PCT_CHANGE_FLOOD` |
| 2c | Ratio, flood window | `flood_S / flood_B` | `RATIO_FLOOD_STUDY_BASELINE` |
| 2d | Ratio, pre-flood window | `pre_S / pre_B` | `RATIO_PRE_STUDY_BASELINE` |
| 2e | Baseline-adjusted ratio | `(flood_S / flood_B) / (pre_S / pre_B)` | `BASELINE_ADJUSTED_RATIO` |
| 2f | Per 100k, flood window | `avg / pop(d) * 100000` | `AVG_WEEKLY_PER_100K_FLOOD_BASELINE/STUDY` |
| 3 | Hotspot district | `flood_S >= 1.5 * flood_B` and `flood_B >= threshold(x)` and both years reported >= 7 flood-window weeks | `KPI_HOTSPOTS` |
| 4 | Peak week | district: `argmax over w of c(d,w,x)`; province: `argmax over w of cases per reporting district`; per year, study window, earliest week on ties | `KPI_PEAK_WEEK.PEAK_ISO_WEEK` |
| 4a | Lag after rain peak | `peak week - wettest week` (same area and year) | `KPI_PEAK_WEEK.WEEKS_AFTER_RAIN_PEAK` |
| 4b | Lag after flood peak | `peak week - FLOOD_REF_WEEK` (36 for 2025: flood peak about weeks 35-38) | `KPI_PEAK_WEEK.WEEKS_AFTER_FLOOD_REF` |
| 5 | Reporting completeness | `count(R(p,w)) / districts in p * 100` | `KPI_REPORTING_COMPLETENESS.COMPLETENESS_PCT` |
| 6 | Cases per 100k (district) | `c(d,w,x) / pop(d) * 100000` | `FACT_DISEASE_WEEKLY.CASES_PER_100K` |

Hotspot thresholds (`threshold(x)`, stored in `DIM_DISEASE.HOTSPOT_MIN_AVG_BASELINE`, cases per reported week in the baseline year's flood window; set on the 2024 baseline, so review them if you change the baseline year):

| Disease | Threshold | Why |
|---|---|---|
| malaria | 200 | EDA rule ("a real base") |
| acute_diarrhoea | 300 | EDA rule, diarrhoea counts run higher |
| bloody_diarrhoea | 100 | about the 75th percentile of district averages |
| typhoid | 35 | about the 75th percentile of district averages |
| cholera_awd, dengue | not rated (NULL) | only printed when in a province's top 10, so the 2024 base is unreliable |

`KPI_HOTSPOTS` also shows `ABOVE_PRE_FLOOD_TREND` (`BASELINE_ADJUSTED_RATIO > 1`): TRUE means the rise is larger than the gap that already existed before the floods.

Other views: `V_CASES_ENRICHED` (base for the KPIs, district x week x disease with labels) and `V_RAIN_VS_CASES` (district-week cases with same-week and 2-week-lagged rain).

Notes:
- In KPI 2, a missing disease row in a week the district reported counts as 0. This is fine for malaria and diarrhoea (almost always top 10) but understates dengue and cholera/AWD. Filter on `FULLY_REPORTED` when comparing.
- Per-100k values are NULL for Hub and Usta Muhammad (no census row). Their parent districts (Lasbela, Jaffarabad) still carry the full census population, so those two parents' per-100k rates are understated.
- KPI 4 rain peaks come from the 16 pakdata weather cities (each district uses its nearest city; province = mean over its districts). Sindh's 2025 flooding was riverine, so the rain peak is only a proxy there; use `WEEKS_AFTER_FLOOD_REF` too.
- Gaps listed in `STAGING.WEEK_DATA_NOTE`, currently 2025 week 46 (missing) and 2024 week 47 (partial), are flagged in `DATA_NOTE`; exclude them from week-by-week comparisons. Neither is inside the KPI 2 windows.
- Karachi South acute diarrhoea jumps from about 86 to 3,538 a week. It looks like a reporting change; it does not pass the hotspot base threshold, but flag it on the dashboard.
- The hotspot guards (thresholds, 7 weeks, 1.5x) are starting values; tune them in `DIM_DISEASE` (05_marts.sql) and the `KPI_HOTSPOTS` view, and update this table.
