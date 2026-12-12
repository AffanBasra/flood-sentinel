# KPI definitions

Years and windows come from the `study_config` view (`athena/01_staging.sql`). Defaults: study (flood) year 2025, baseline 2024, study window ISO weeks 22 to 48, pre-flood window 22 to 27, flood window 28 to 40. To study another year, change that one row and merge; the views redeploy. Provinces: Sindh, KP, Balochistan.

In the formulas, `flood_S` / `flood_B` are the flood-window averages for the study and baseline years, and `pre_S` / `pre_B` the pre-flood ones.

Notation: `c(d,w,x)` = suspected cases in district d, week w, disease x. `R(p,w)` = set of districts in province p that reported in week w (any disease with a number). `pop(d)` = Census 2023 population (NULL for Hub and Usta Muhammad, which have no census row).

All KPI views are in the Athena database `flood_sentinel` (`athena/03_kpi_views.sql`). Names are fixed because `athena/run.py` checks them and `bi/export_kpis_to_sheets.py` copies them to the dashboard's Sheet: `kpi_weekly_province`, `kpi_district_change`, `kpi_hotspots`, `kpi_peak_week`, `kpi_reporting_completeness`.

| # | KPI | Formula | View.column |
|---|---|---|---|
| 1 | Weekly cases by province | `sum over d in p of c(d,w,x)` | `kpi_weekly_province.cases` |
| 1a | Cases per reporting district | `cases / count(R(p,w))` | `kpi_weekly_province.cases_per_reporting_district` |
| 1b | Rate per 100k reporting population | `cases in census districts / sum over d in R(p,w) of pop(d) * 100000` | `kpi_weekly_province.cases_per_100k_reporting_pop` |
| 2 | District average weekly cases | `avg(d,x,y,window) = sum over w in window of c(d,w,x) / weeks d reported in that window and year` | `kpi_district_change.avg_weekly_flood_baseline/study`, `avg_weekly_pre_baseline/study` |
| 2a | Absolute change, flood window | `flood_S - flood_B` | `abs_change_flood` |
| 2b | Percent change, flood window | `(flood_S - flood_B) / flood_B * 100` | `pct_change_flood` |
| 2c | Ratio, flood window | `flood_S / flood_B` | `ratio_flood_study_baseline` |
| 2d | Ratio, pre-flood window | `pre_S / pre_B` | `ratio_pre_study_baseline` |
| 2e | Baseline-adjusted ratio | `(flood_S / flood_B) / (pre_S / pre_B)` | `baseline_adjusted_ratio` |
| 2f | Per 100k, flood window | `avg / pop(d) * 100000` | `avg_weekly_per_100k_flood_baseline/study` |
| 3 | Hotspot district | `flood_S >= 1.5 * flood_B` and `flood_B >= threshold(x)` and both years reported >= 7 flood-window weeks | `kpi_hotspots` |
| 4 | Peak week | district: `argmax over w of c(d,w,x)`; province: `argmax over w of cases per reporting district`; per year, study window, earliest week on ties | `kpi_peak_week.peak_iso_week` |
| 4a | Lag after rain peak | `peak week - wettest week` (same area and year) | `kpi_peak_week.weeks_after_rain_peak` |
| 4b | Lag after flood peak | `peak week - flood_ref_week` (36 for 2025: flood peak about weeks 35-38) | `kpi_peak_week.weeks_after_flood_ref` |
| 5 | Reporting completeness | `count(R(p,w)) / districts in p * 100` | `kpi_reporting_completeness.completeness_pct` |
| 6 | Cases per 100k (district) | `c(d,w,x) / pop(d) * 100000` | `fact_disease_weekly.cases_per_100k` |

Hotspot thresholds (`threshold(x)`, stored in `dim_disease.hotspot_min_avg_baseline`, cases per reported week in the baseline year's flood window; set on the 2024 baseline, so review them if you change the baseline year):

| Disease | Threshold | Why |
|---|---|---|
| malaria | 200 | EDA rule ("a real base") |
| acute_diarrhoea | 300 | EDA rule, diarrhoea counts run higher |
| bloody_diarrhoea | 100 | about the 75th percentile of district averages |
| typhoid | 35 | about the 75th percentile of district averages |
| cholera_awd, dengue | not rated (NULL) | only printed when in a province's top 10, so the 2024 base is unreliable |

`kpi_hotspots` also shows `above_pre_flood_trend` (`baseline_adjusted_ratio > 1`): TRUE means the rise is larger than the gap that already existed before the floods.

Other views: `v_cases_enriched` (base for the KPIs, district x week x disease with labels) and `v_rain_vs_cases` (district-week cases with same-week and 2-week-lagged rain).

Notes:
- In KPI 2, a missing disease row in a week the district reported counts as 0. This is fine for malaria and diarrhoea (almost always top 10) but understates dengue and cholera/AWD. Filter on `fully_reported` when comparing.
- Per-100k values are NULL for Hub and Usta Muhammad (no census row). Their parent districts (Lasbela, Jaffarabad) still carry the full census population, so those two parents' per-100k rates are understated.
- KPI 4 rain peaks come from the 16 pakdata weather cities (each district uses its nearest city; province = mean over its districts). Sindh's 2025 flooding was riverine, so the rain peak is only a proxy there; use `weeks_after_flood_ref` too.
- Gaps listed in `week_data_note`, currently 2025 week 46 (missing) and 2024 week 47 (partial), are flagged in `data_note`; exclude them from week-by-week comparisons. Neither is inside the KPI 2 windows.
- Karachi South acute diarrhoea jumps from about 86 to 3,538 a week. It looks like a reporting change; it does not pass the hotspot base threshold, but flag it on the dashboard.
- The hotspot guards (thresholds, 7 weeks, 1.5x) are starting values; tune them in `dim_disease` (`athena/02_marts.sql`) and the `kpi_hotspots` view, and update this table.
