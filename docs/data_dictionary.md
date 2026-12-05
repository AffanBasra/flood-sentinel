# Data dictionary (ANALYTICS schema)

All column names are unquoted ASCII upper snake case.

## DIM_DISTRICT (one row per district: Census 2023 districts in Sindh, KP, Balochistan, plus Hub and Usta Muhammad)
| Column | Type | Description |
|---|---|---|
| DISTRICT_ID | number | PK. Census `district_code`; 9900001 (Hub) and 9900002 (Usta Muhammad) are made-up codes from `STAGING.EXTRA_DISTRICT` |
| DISTRICT | text | Census 2023 name (the name standard), or the IDSR name for the two extra districts |
| PROVINCE | text | Sindh, Khyber Pakhtunkhwa, Balochistan |
| DIVISION | text | Census division (NULL for extra districts) |
| IN_CENSUS | boolean | FALSE for Hub and Usta Muhammad |
| CENSUS_PARENT_DISTRICT | text | census district that still contains an extra district's population (Lasbela, Jaffarabad) |
| POPULATION_2023 | number | Census 2023 population, NULL for extra districts |
| WEATHER_CITY | text | pakdata city used for this district's weather |
| WEATHER_CITY_IS_DEFAULT | boolean | TRUE if the province default city was used |
| FLOOD2022_POP_EXPOSED_SHARE | float | Share of population exposed to 2022 floods (UNOSAT, Aug 2022) |

## Study settings (STAGING.STUDY_CONFIG)
One row; edit it to study another year, then rebuild the marts. Defaults in brackets.
| Column | Description |
|---|---|
| BASELINE_YEAR | comparison year (2024) |
| STUDY_YEAR | flood year (2025) |
| STUDY_WEEK_FROM / STUDY_WEEK_TO | ISO weeks shown in the KPI views (22-48) |
| PRE_WEEK_FROM / PRE_WEEK_TO | pre-flood window (22-27) |
| FLOOD_WEEK_FROM / FLOOD_WEEK_TO | flood window (28-40) |
| FLOOD_REF_WEEK | middle of the study year's flood peak, for lag KPIs (36) |

Known gaps in the bulletin series are rows in `STAGING.WEEK_DATA_NOTE` (YEAR, ISO_WEEK, NOTE).

## DIM_WEEK (one row per ISO week, 2000 to 2099)
| Column | Type | Description |
|---|---|---|
| WEEK_ID | number | PK. `year * 100 + iso_week`, e.g. 202530 |
| YEAR | number | ISO year |
| ISO_WEEK | number | 1 to 53 |
| ISO_YEAR_WEEK | text | e.g. `2025-W30` |
| WEEK_START_DATE / WEEK_END_DATE | date | Monday / Sunday |
| IS_STUDY_YEAR / IS_BASELINE_YEAR | boolean | YEAR = STUDY_YEAR / BASELINE_YEAR |
| PERIOD | text | `study`, `baseline`, or NULL for other years |
| IS_STUDY_WINDOW | boolean | week in STUDY_WEEK_FROM..TO |
| IS_PRE_FLOOD_WINDOW | boolean | week in PRE_WEEK_FROM..TO |
| IS_FLOOD_WINDOW | boolean | week in FLOOD_WEEK_FROM..TO |
| DATA_NOTE | text | from `STAGING.WEEK_DATA_NOTE`, e.g. `missing` (2025 W46), `partial` (2024 W47), else NULL |

## DIM_DISEASE
| Column | Type | Description |
|---|---|---|
| DISEASE_ID | number | PK |
| DISEASE | text | key: malaria, acute_diarrhoea, bloody_diarrhoea, typhoid, cholera_awd, dengue |
| DISEASE_LABEL | text | display name |
| TRANSMISSION | text | waterborne or vector-borne |
| FULLY_REPORTED | boolean | FALSE for dengue and cholera_awd (top 10 only) |
| HOTSPOT_MIN_AVG_BASELINE | number | minimum baseline-year flood-window average for `KPI_HOTSPOTS`; NULL = not rated |

## FACT_DISEASE_WEEKLY (grain: district x week x disease, reported rows only)
| Column | Type | Description |
|---|---|---|
| WEEK_ID | number | FK DIM_WEEK |
| DISTRICT_ID | number | FK DIM_DISTRICT |
| DISEASE_ID | number | FK DIM_DISEASE |
| CASES | number | suspected cases (IDSR rows that map to the same district are summed, e.g. Kurram, South Waziristan parts) |
| CASES_PER_100K | float | `CASES / POPULATION_2023 * 100000`; NULL when there is no census population |
| SOURCE_PDF | text | bulletin file name (lineage) |

## FACT_DISTRICT_REPORTING (grain: district x week the district reported)
| Column | Type | Description |
|---|---|---|
| WEEK_ID | number | FK DIM_WEEK |
| DISTRICT_ID | number | FK DIM_DISTRICT |

## FACT_WEATHER_WEEKLY (grain: district x week)
| Column | Type | Description |
|---|---|---|
| WEEK_ID | number | FK DIM_WEEK |
| DISTRICT_ID | number | FK DIM_DISTRICT |
| WEATHER_CITY | text | source city |
| PRECIP_MM_SUM / RAIN_MM_SUM | float | weekly total, mm |
| PRECIP_MM_MAX_DAY | float | wettest day of the week, mm |
| TEMP_MEAN_C | float | weekly mean of daily mean temperature |
| REL_HUMIDITY_MEAN_PCT | float | weekly mean relative humidity |
| N_DAYS | number | days in the week with data (7 expected) |

## FACT_DISTRICT_PROFILE (grain: district, static; every DIM_DISTRICT row, census columns NULL for extra districts)
| Column | Type | Description |
|---|---|---|
| DISTRICT_ID | number | PK / FK DIM_DISTRICT |
| POPULATION_2023, POPULATION_2017 | number | Census population |
| AREA_SQ_KM | number | area |
| POP_DENSITY_PER_SQ_KM | float | `POPULATION_2023 / AREA_SQ_KM` |
| URBAN_PCT, LITERACY_RATE_PCT | float | Census 2023 |
| HH_DRINKING_WATER_INSIDE_PCT | float | households with drinking water inside the home |
| HH_NO_TOILET_PCT | float | households with no toilet |
| FLOOD2022_POP_EXPOSED_SHARE | float | copied from DIM_DISTRICT for easy filtering |

## KPI views (formulas in `docs/kpis.md`)

Views cover the baseline and study years and the study window from `STAGING.STUDY_CONFIG`
(defaults: 2024 vs 2025, weeks 22-48, pre-flood 22-27, flood 28-40). `*_BASELINE` and
`*_STUDY` columns refer to those two years.

### KPI_WEEKLY_PROVINCE (grain: province x year x week x disease, study window)
| Column | Type | Description |
|---|---|---|
| PROVINCE, YEAR, ISO_WEEK, DISEASE | text / number | keys |
| PERIOD | text | `baseline` or `study` |
| CASES | number | total suspected cases |
| DISTRICTS_REPORTING | number | districts in the province that reported that week |
| CASES_PER_REPORTING_DISTRICT | float | `CASES / DISTRICTS_REPORTING` |
| CASES_PER_100K_REPORTING_POP | float | cases in census districts per 100k population of reporting census districts |
| WEEK_ID, ISO_YEAR_WEEK, WEEK_START_DATE, DATA_NOTE | | from DIM_WEEK |
| DISEASE_LABEL, FULLY_REPORTED | | from DIM_DISEASE |

### KPI_DISTRICT_CHANGE (grain: district x disease)
| Column | Type | Description |
|---|---|---|
| DISTRICT, PROVINCE, DISEASE | text | keys |
| AVG_WEEKLY_FLOOD_BASELINE, AVG_WEEKLY_FLOOD_STUDY | float | average cases per reported week, flood window |
| ABS_CHANGE_FLOOD, PCT_CHANGE_FLOOD, RATIO_FLOOD_STUDY_BASELINE | float | study vs baseline, flood window |
| AVG_WEEKLY_PRE_BASELINE, AVG_WEEKLY_PRE_STUDY | float | average cases per reported week, pre-flood window |
| RATIO_PRE_STUDY_BASELINE | float | study vs baseline, pre-flood window |
| BASELINE_ADJUSTED_RATIO | float | `RATIO_FLOOD_STUDY_BASELINE / RATIO_PRE_STUDY_BASELINE` |
| AVG_WEEKLY_PER_100K_FLOOD_BASELINE, AVG_WEEKLY_PER_100K_FLOOD_STUDY | float | per 100k; NULL with no census population |
| WEEKS_REPORTED_PRE_BASELINE, WEEKS_REPORTED_PRE_STUDY | number | weeks reported in the pre-flood window (6 by default) |
| WEEKS_REPORTED_FLOOD_BASELINE, WEEKS_REPORTED_FLOOD_STUDY | number | weeks reported in the flood window (13 by default) |
| BASELINE_YEAR, STUDY_YEAR | number | the years compared, from STUDY_CONFIG |
| DISEASE_LABEL, FULLY_REPORTED | | from DIM_DISEASE |
| DISTRICT_ID, IN_CENSUS, POPULATION_2023, FLOOD2022_POP_EXPOSED_SHARE | | from DIM_DISTRICT |

### KPI_HOTSPOTS (subset of KPI_DISTRICT_CHANGE that passes the hotspot rule)
| Column | Type | Description |
|---|---|---|
| DISTRICT, PROVINCE, DISEASE | text | keys |
| AVG_WEEKLY_FLOOD_BASELINE/STUDY, PCT_CHANGE_FLOOD, RATIO_FLOOD_STUDY_BASELINE | float | as in KPI_DISTRICT_CHANGE |
| AVG_WEEKLY_PRE_BASELINE/STUDY, BASELINE_ADJUSTED_RATIO | float | as in KPI_DISTRICT_CHANGE |
| ABOVE_PRE_FLOOD_TREND | boolean | `BASELINE_ADJUSTED_RATIO > 1` |
| AVG_WEEKLY_PER_100K_FLOOD_BASELINE/STUDY | float | as in KPI_DISTRICT_CHANGE |
| WEEKS_REPORTED_FLOOD_BASELINE/STUDY | number | as in KPI_DISTRICT_CHANGE |
| MIN_AVG_BASELINE_THRESHOLD, MIN_RATIO_THRESHOLD, MIN_WEEKS_REPORTED | number | rule values used (threshold per disease, 1.5, 7) |
| BASELINE_YEAR, STUDY_YEAR | number | the years compared |
| DISEASE_LABEL, DISTRICT_ID, POPULATION_2023 | | labels |

### KPI_PEAK_WEEK (grain: GEO_LEVEL x province x district x disease x year)
| Column | Type | Description |
|---|---|---|
| GEO_LEVEL | text | `district` or `province` |
| PROVINCE, DISTRICT, DISEASE, YEAR | | keys (DISTRICT is NULL on province rows) |
| PEAK_ISO_WEEK, PEAK_WEEK_START | number / date | week with the highest value in the study window, earliest on ties |
| PEAK_METRIC | text | `CASES` (district rows) or `CASES_PER_REPORTING_DISTRICT` (province rows) |
| PEAK_VALUE | float | value of PEAK_METRIC in the peak week |
| PEAK_CASES_PER_100K | float | district: cases per 100k; province: per 100k reporting population |
| RAIN_PEAK_ISO_WEEK, RAIN_PEAK_MM | number / float | wettest week (district: its weather city; province: mean over its districts) |
| WEEKS_AFTER_RAIN_PEAK | number | `PEAK_ISO_WEEK - RAIN_PEAK_ISO_WEEK` |
| FLOOD_REF_WEEK | number | STUDY_CONFIG.FLOOD_REF_WEEK (36 for 2025: middle of weeks 35-38) |
| WEEKS_AFTER_FLOOD_REF | number | `PEAK_ISO_WEEK - FLOOD_REF_WEEK` |
| DISTRICT_ID | number | NULL on province rows |

### KPI_REPORTING_COMPLETENESS (grain: province x year x week, study window)
| Column | Type | Description |
|---|---|---|
| PROVINCE, YEAR, ISO_WEEK | | keys |
| PERIOD | text | `baseline` or `study` |
| DISTRICTS_REPORTING | number | districts that reported (0 if no bulletin) |
| DISTRICTS_TOTAL | number | districts in DIM_DISTRICT for the province |
| COMPLETENESS_PCT | float | `DISTRICTS_REPORTING / DISTRICTS_TOTAL * 100` |
| WEEK_ID, ISO_YEAR_WEEK, WEEK_START_DATE, DATA_NOTE | | from DIM_WEEK |

### Supporting views
- `V_CASES_ENRICHED`: FACT_DISEASE_WEEKLY joined to all three dimensions, study window of the baseline and study years (with `PERIOD`).
- `V_RAIN_VS_CASES`: district-week waterborne and vector-borne cases, `ALL_CASES_PER_100K`, same-week rain (`RAIN_MM_SUM`) and 2-week-lagged rain (`RAIN_MM_SUM_LAG2`), temperature and humidity.

## Access
`LOOKER_READER` role (commented block at the end of `snowflake/06_kpi_views.sql`): USAGE on `FLOOD_WH`, the database and `ANALYTICS`, and SELECT on all current and future views in `ANALYTICS`. No table, RAW or STAGING access.
