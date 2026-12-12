# Data dictionary (Athena views)

All views live in the `flood_sentinel` database in Athena (`athena/*.sql`). Column names are lower snake case.

## dim_district (one row per district: Census 2023 districts in Sindh, KP, Balochistan, plus Hub and Usta Muhammad)
| Column | Type | Description |
|---|---|---|
| district_id | number | PK. Census `district_code`; 9900001 (Hub) and 9900002 (Usta Muhammad) are made-up codes from `extra_district` |
| district | text | Census 2023 name (the name standard), or the IDSR name for the two extra districts |
| province | text | Sindh, Khyber Pakhtunkhwa, Balochistan |
| division | text | Census division (NULL for extra districts) |
| in_census | boolean | FALSE for Hub and Usta Muhammad |
| census_parent_district | text | census district that still contains an extra district's population (Lasbela, Jaffarabad) |
| population_2023 | number | Census 2023 population, NULL for extra districts |
| weather_city | text | pakdata city used for this district's weather |
| weather_city_is_default | boolean | TRUE if the province default city was used |
| flood2022_pop_exposed_share | float | Share of population exposed to 2022 floods (UNOSAT, Aug 2022) |

## Study settings (study_config)
One row in `athena/01_staging.sql`; edit it to study another year and merge, and the views redeploy. Defaults in brackets.
| Column | Description |
|---|---|
| baseline_year | comparison year (2024) |
| study_year | flood year (2025) |
| study_week_from / study_week_to | ISO weeks shown in the KPI views (22-48) |
| pre_week_from / pre_week_to | pre-flood window (22-27) |
| flood_week_from / flood_week_to | flood window (28-40) |
| flood_ref_week | middle of the study year's flood peak, for lag KPIs (36) |

Known gaps in the bulletin series are rows in `week_data_note` (year, iso_week, note).

## dim_week (one row per ISO week, 2000 to 2099)
| Column | Type | Description |
|---|---|---|
| week_id | number | PK. `year * 100 + iso_week`, e.g. 202530 |
| year | number | ISO year |
| iso_week | number | 1 to 53 |
| iso_year_week | text | e.g. `2025-W30` |
| week_start_date / week_end_date | date | Monday / Sunday |
| is_study_year / is_baseline_year | boolean | year = study_year / baseline_year |
| period | text | `study`, `baseline`, or NULL for other years |
| is_study_window | boolean | week in study_week_from..TO |
| is_pre_flood_window | boolean | week in pre_week_from..TO |
| is_flood_window | boolean | week in flood_week_from..TO |
| data_note | text | from `week_data_note`, e.g. `missing` (2025 W46), `partial` (2024 W47), else NULL |

## dim_disease
| Column | Type | Description |
|---|---|---|
| disease_id | number | PK |
| disease | text | key: malaria, acute_diarrhoea, bloody_diarrhoea, typhoid, cholera_awd, dengue |
| disease_label | text | display name |
| transmission | text | waterborne or vector-borne |
| fully_reported | boolean | FALSE for dengue and cholera_awd (top 10 only) |
| hotspot_min_avg_baseline | number | minimum baseline-year flood-window average for `kpi_hotspots`; NULL = not rated |

## fact_disease_weekly (grain: district x week x disease, reported rows only)
| Column | Type | Description |
|---|---|---|
| week_id | number | FK dim_week |
| district_id | number | FK dim_district |
| disease_id | number | FK dim_disease |
| cases | number | suspected cases (IDSR rows that map to the same district are summed, e.g. Kurram, South Waziristan parts) |
| cases_per_100k | float | `cases / population_2023 * 100000`; NULL when there is no census population |
| source_pdf | text | bulletin file name (lineage) |

## fact_district_reporting (grain: district x week the district reported)
| Column | Type | Description |
|---|---|---|
| week_id | number | FK dim_week |
| district_id | number | FK dim_district |

## fact_weather_weekly (grain: district x week)
| Column | Type | Description |
|---|---|---|
| week_id | number | FK dim_week |
| district_id | number | FK dim_district |
| weather_city | text | source city |
| precip_mm_sum / rain_mm_sum | float | weekly total, mm |
| precip_mm_max_day | float | wettest day of the week, mm |
| temp_mean_c | float | weekly mean of daily mean temperature |
| rel_humidity_mean_pct | float | weekly mean relative humidity |
| n_days | number | days in the week with data (7 expected) |

## fact_district_profile (grain: district, static; every dim_district row, census columns NULL for extra districts)
| Column | Type | Description |
|---|---|---|
| district_id | number | PK / FK dim_district |
| population_2023, population_2017 | number | Census population |
| area_sq_km | number | area |
| pop_density_per_sq_km | float | `population_2023 / area_sq_km` |
| urban_pct, literacy_rate_pct | float | Census 2023 |
| hh_drinking_water_inside_pct | float | households with drinking water inside the home |
| hh_no_toilet_pct | float | households with no toilet |
| flood2022_pop_exposed_share | float | copied from dim_district for easy filtering |

## KPI views (formulas in `docs/kpis.md`)

Views cover the baseline and study years and the study window from `study_config`
(defaults: 2024 vs 2025, weeks 22-48, pre-flood 22-27, flood 28-40). `*_baseline` and
`*_study` columns refer to those two years.

### kpi_weekly_province (grain: province x year x week x disease, study window)
| Column | Type | Description |
|---|---|---|
| province, year, iso_week, disease | text / number | keys |
| period | text | `baseline` or `study` |
| cases | number | total suspected cases |
| districts_reporting | number | districts in the province that reported that week |
| cases_per_reporting_district | float | `cases / districts_reporting` |
| cases_per_100k_reporting_pop | float | cases in census districts per 100k population of reporting census districts |
| week_id, iso_year_week, week_start_date, data_note | | from dim_week |
| disease_label, fully_reported | | from dim_disease |

### kpi_district_change (grain: district x disease)
| Column | Type | Description |
|---|---|---|
| district, province, disease | text | keys |
| avg_weekly_flood_baseline, avg_weekly_flood_study | float | average cases per reported week, flood window |
| abs_change_flood, pct_change_flood, ratio_flood_study_baseline | float | study vs baseline, flood window |
| avg_weekly_pre_baseline, avg_weekly_pre_study | float | average cases per reported week, pre-flood window |
| ratio_pre_study_baseline | float | study vs baseline, pre-flood window |
| baseline_adjusted_ratio | float | `ratio_flood_study_baseline / ratio_pre_study_baseline` |
| avg_weekly_per_100k_flood_baseline, avg_weekly_per_100k_flood_study | float | per 100k; NULL with no census population |
| weeks_reported_pre_baseline, weeks_reported_pre_study | number | weeks reported in the pre-flood window (6 by default) |
| weeks_reported_flood_baseline, weeks_reported_flood_study | number | weeks reported in the flood window (13 by default) |
| baseline_year, study_year | number | the years compared, from study_config |
| disease_label, fully_reported | | from dim_disease |
| district_id, in_census, population_2023, flood2022_pop_exposed_share | | from dim_district |

### kpi_hotspots (subset of kpi_district_change that passes the hotspot rule)
| Column | Type | Description |
|---|---|---|
| district, province, disease | text | keys |
| avg_weekly_flood_baseline/study, pct_change_flood, ratio_flood_study_baseline | float | as in kpi_district_change |
| avg_weekly_pre_baseline/study, baseline_adjusted_ratio | float | as in kpi_district_change |
| above_pre_flood_trend | boolean | `baseline_adjusted_ratio > 1` |
| avg_weekly_per_100k_flood_baseline/study | float | as in kpi_district_change |
| weeks_reported_flood_baseline/study | number | as in kpi_district_change |
| min_avg_baseline_threshold, min_ratio_threshold, min_weeks_reported | number | rule values used (threshold per disease, 1.5, 7) |
| baseline_year, study_year | number | the years compared |
| disease_label, district_id, population_2023 | | labels |

### kpi_peak_week (grain: geo_level x province x district x disease x year)
| Column | Type | Description |
|---|---|---|
| geo_level | text | `district` or `province` |
| province, district, disease, year | | keys (district is NULL on province rows) |
| peak_iso_week, peak_week_start | number / date | week with the highest value in the study window, earliest on ties |
| peak_metric | text | `CASES` (district rows) or `CASES_PER_REPORTING_DISTRICT` (province rows), as text values |
| peak_value | float | value of peak_metric in the peak week |
| peak_cases_per_100k | float | district: cases per 100k; province: per 100k reporting population |
| rain_peak_iso_week, rain_peak_mm | number / float | wettest week (district: its weather city; province: mean over its districts) |
| weeks_after_rain_peak | number | `peak_iso_week - rain_peak_iso_week` |
| flood_ref_week | number | study_config.flood_ref_week (36 for 2025: middle of weeks 35-38) |
| weeks_after_flood_ref | number | `peak_iso_week - flood_ref_week` |
| district_id | number | NULL on province rows |

### kpi_reporting_completeness (grain: province x year x week, study window)
| Column | Type | Description |
|---|---|---|
| province, year, iso_week | | keys |
| period | text | `baseline` or `study` |
| districts_reporting | number | districts that reported (0 if no bulletin) |
| districts_total | number | districts in dim_district for the province |
| completeness_pct | float | `districts_reporting / districts_total * 100` |
| week_id, iso_year_week, week_start_date, data_note | | from dim_week |

### Supporting views
- `v_cases_enriched`: fact_disease_weekly joined to all three dimensions, study window of the baseline and study years (with `period`).
- `v_rain_vs_cases`: district-week waterborne and vector-borne cases, `all_cases_per_100k`, same-week rain (`rain_mm_sum`) and 2-week-lagged rain (`rain_mm_sum_lag2`), temperature and humidity.
