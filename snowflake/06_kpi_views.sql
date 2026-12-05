-- 06_kpi_views.sql: KPI views for Looker Studio and the Google Sheets export.
-- Years and week windows come from STAGING.STUDY_CONFIG (04_staging.sql), through the
-- DIM_WEEK flags: PERIOD = 'baseline' or 'study', IS_STUDY_WINDOW, IS_PRE_FLOOD_WINDOW,
-- IS_FLOOD_WINDOW. Defaults: 2024 baseline vs 2025 flood year, study window weeks 22-48,
-- pre-flood 22-27, flood 28-40. Pre-flood and flood windows must lie inside the study window.
-- Columns compare the two periods as *_BASELINE / *_STUDY; BASELINE_YEAR and STUDY_YEAR
-- say which years those are.
-- Rates use reporting districts only, because district reporting varies week to week
-- (Balochistan: 18-35 districts per week). See docs/kpis.md.
--
-- View names are fixed: bi/export_kpis_to_sheets.py reads exactly
--   KPI_WEEKLY_PROVINCE, KPI_DISTRICT_CHANGE, KPI_HOTSPOTS, KPI_PEAK_WEEK,
--   KPI_REPORTING_COMPLETENESS.
-- All column names are unquoted, so they are ASCII upper snake case.
-- Districts without a census row (Hub, Usta Muhammad) have NULL population, so their
-- per-100k values are NULL; counts and per-reporting-district rates still include them.

USE ROLE SYSADMIN;
USE WAREHOUSE FLOOD_WH;
USE SCHEMA FLOOD_SENTINEL.ANALYTICS;

-- Old names from earlier versions of this file.
DROP VIEW IF EXISTS ANALYTICS.V_WEEKLY_CASES_PROVINCE;
DROP VIEW IF EXISTS ANALYTICS.V_DISTRICT_CHANGE_W28_40;
DROP VIEW IF EXISTS ANALYTICS.V_HOTSPOT_DISTRICTS;
DROP VIEW IF EXISTS ANALYTICS.V_PEAK_WEEK;
DROP VIEW IF EXISTS ANALYTICS.V_REPORTING_COMPLETENESS;

-- Base: one row per district x week x disease with all labels
-- (study window of the baseline and study years only)
CREATE OR REPLACE VIEW ANALYTICS.V_CASES_ENRICHED AS
SELECT
  W.WEEK_ID, W.YEAR, W.PERIOD, W.ISO_WEEK, W.ISO_YEAR_WEEK, W.WEEK_START_DATE,
  W.IS_PRE_FLOOD_WINDOW, W.IS_FLOOD_WINDOW, W.DATA_NOTE,
  D.DISTRICT_ID, D.DISTRICT, D.PROVINCE, D.IN_CENSUS, D.POPULATION_2023,
  X.DISEASE, X.DISEASE_LABEL, X.TRANSMISSION, X.FULLY_REPORTED,
  F.CASES, F.CASES_PER_100K
FROM ANALYTICS.FACT_DISEASE_WEEKLY F
JOIN ANALYTICS.DIM_WEEK W     ON W.WEEK_ID = F.WEEK_ID
JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT_ID = F.DISTRICT_ID
JOIN ANALYTICS.DIM_DISEASE X  ON X.DISEASE_ID = F.DISEASE_ID
WHERE W.IS_STUDY_WINDOW AND W.PERIOD IS NOT NULL;

-- ---------------------------------------------------------------------------
-- KPI_WEEKLY_PROVINCE: weekly cases by province, disease and year,
-- with per-reporting-district and per-100k-reporting-population rates.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.KPI_WEEKLY_PROVINCE AS
WITH REP AS (
  SELECT R.WEEK_ID, D.PROVINCE,
         COUNT(*)               AS DISTRICTS_REPORTING,
         SUM(D.POPULATION_2023) AS REPORTING_POPULATION      -- NULL populations are skipped
  FROM ANALYTICS.FACT_DISTRICT_REPORTING R
  JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT_ID = R.DISTRICT_ID
  GROUP BY 1, 2
),
C AS (
  SELECT WEEK_ID, YEAR, PERIOD, ISO_WEEK, ISO_YEAR_WEEK, WEEK_START_DATE, DATA_NOTE,
         PROVINCE, DISEASE, DISEASE_LABEL, FULLY_REPORTED,
         SUM(CASES)                                           AS CASES,
         SUM(IFF(POPULATION_2023 IS NOT NULL, CASES, 0))      AS CASES_IN_CENSUS_DISTRICTS
  FROM ANALYTICS.V_CASES_ENRICHED
  GROUP BY ALL
)
SELECT
  C.PROVINCE,
  C.YEAR,
  C.PERIOD,
  C.ISO_WEEK,
  C.DISEASE,
  C.CASES,
  REP.DISTRICTS_REPORTING,
  ROUND(C.CASES / NULLIF(REP.DISTRICTS_REPORTING, 0)::FLOAT, 2)                         AS CASES_PER_REPORTING_DISTRICT,
  ROUND(C.CASES_IN_CENSUS_DISTRICTS * 100000 / NULLIF(REP.REPORTING_POPULATION, 0)::FLOAT, 3)
                                                                                 AS CASES_PER_100K_REPORTING_POP,
  C.WEEK_ID, C.ISO_YEAR_WEEK, C.WEEK_START_DATE, C.DATA_NOTE,
  C.DISEASE_LABEL, C.FULLY_REPORTED
FROM C
LEFT JOIN REP ON REP.WEEK_ID = C.WEEK_ID AND REP.PROVINCE = C.PROVINCE;

-- ---------------------------------------------------------------------------
-- KPI_DISTRICT_CHANGE: average weekly cases per district and disease in the
-- flood window and the pre-flood window, baseline year and study year.
-- Average = cases / weeks the district reported in that window and year.
-- A missing disease row in a reported week counts as 0 (understates partially
-- reported diseases: see FULLY_REPORTED).
-- BASELINE_ADJUSTED_RATIO = (flood study / flood baseline) / (pre study / pre baseline):
-- above 1 means the flood-window rise is bigger than the gap that already existed.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.KPI_DISTRICT_CHANGE AS
WITH REP AS (
  SELECT R.DISTRICT_ID, W.PERIOD, IFF(W.IS_FLOOD_WINDOW, 'FLOOD', 'PRE') AS WIN,
         COUNT(*) AS WEEKS_REPORTED
  FROM ANALYTICS.FACT_DISTRICT_REPORTING R
  JOIN ANALYTICS.DIM_WEEK W ON W.WEEK_ID = R.WEEK_ID
  WHERE (W.IS_FLOOD_WINDOW OR W.IS_PRE_FLOOD_WINDOW) AND W.PERIOD IS NOT NULL
  GROUP BY 1, 2, 3
),
CS AS (
  SELECT DISTRICT_ID, DISEASE, PERIOD, IFF(IS_FLOOD_WINDOW, 'FLOOD', 'PRE') AS WIN,
         SUM(CASES) AS CASES
  FROM ANALYTICS.V_CASES_ENRICHED
  WHERE IS_FLOOD_WINDOW OR IS_PRE_FLOOD_WINDOW
  GROUP BY 1, 2, 3, 4
),
BASE AS (
  SELECT REP.DISTRICT_ID, X.DISEASE, REP.PERIOD, REP.WIN, REP.WEEKS_REPORTED,
         COALESCE(CS.CASES, 0) / REP.WEEKS_REPORTED AS AVG_WEEKLY
  FROM REP
  CROSS JOIN ANALYTICS.DIM_DISEASE X
  LEFT JOIN CS ON CS.DISTRICT_ID = REP.DISTRICT_ID AND CS.DISEASE = X.DISEASE
              AND CS.PERIOD = REP.PERIOD AND CS.WIN = REP.WIN
),
WIDE AS (
  SELECT DISTRICT_ID, DISEASE,
         MAX(IFF(WIN = 'PRE'   AND PERIOD = 'baseline', WEEKS_REPORTED, NULL)) AS WEEKS_REPORTED_PRE_BASELINE,
         MAX(IFF(WIN = 'PRE'   AND PERIOD = 'study',    WEEKS_REPORTED, NULL)) AS WEEKS_REPORTED_PRE_STUDY,
         MAX(IFF(WIN = 'FLOOD' AND PERIOD = 'baseline', WEEKS_REPORTED, NULL)) AS WEEKS_REPORTED_FLOOD_BASELINE,
         MAX(IFF(WIN = 'FLOOD' AND PERIOD = 'study',    WEEKS_REPORTED, NULL)) AS WEEKS_REPORTED_FLOOD_STUDY,
         MAX(IFF(WIN = 'PRE'   AND PERIOD = 'baseline', AVG_WEEKLY, NULL))     AS PB,
         MAX(IFF(WIN = 'PRE'   AND PERIOD = 'study',    AVG_WEEKLY, NULL))     AS PS,
         MAX(IFF(WIN = 'FLOOD' AND PERIOD = 'baseline', AVG_WEEKLY, NULL))     AS FB,
         MAX(IFF(WIN = 'FLOOD' AND PERIOD = 'study',    AVG_WEEKLY, NULL))     AS FS
  FROM BASE
  GROUP BY 1, 2
)
SELECT
  D.DISTRICT,
  D.PROVINCE,
  W.DISEASE,
  ROUND(W.FB, 2)                                                     AS AVG_WEEKLY_FLOOD_BASELINE,
  ROUND(W.FS, 2)                                                     AS AVG_WEEKLY_FLOOD_STUDY,
  ROUND(W.FS - W.FB, 2)                                              AS ABS_CHANGE_FLOOD,
  ROUND((W.FS - W.FB) / NULLIF(W.FB, 0) * 100, 1)                    AS PCT_CHANGE_FLOOD,
  ROUND(W.FS / NULLIF(W.FB, 0), 3)                                   AS RATIO_FLOOD_STUDY_BASELINE,
  ROUND(W.PB, 2)                                                     AS AVG_WEEKLY_PRE_BASELINE,
  ROUND(W.PS, 2)                                                     AS AVG_WEEKLY_PRE_STUDY,
  ROUND(W.PS / NULLIF(W.PB, 0), 3)                                   AS RATIO_PRE_STUDY_BASELINE,
  ROUND((W.FS / NULLIF(W.FB, 0)) / NULLIF(W.PS / NULLIF(W.PB, 0), 0), 3)
                                                                     AS BASELINE_ADJUSTED_RATIO,
  ROUND(W.FB / NULLIF(D.POPULATION_2023, 0) * 100000, 3)             AS AVG_WEEKLY_PER_100K_FLOOD_BASELINE,
  ROUND(W.FS / NULLIF(D.POPULATION_2023, 0) * 100000, 3)             AS AVG_WEEKLY_PER_100K_FLOOD_STUDY,
  W.WEEKS_REPORTED_PRE_BASELINE, W.WEEKS_REPORTED_PRE_STUDY,
  W.WEEKS_REPORTED_FLOOD_BASELINE, W.WEEKS_REPORTED_FLOOD_STUDY,
  C.BASELINE_YEAR, C.STUDY_YEAR,
  X.DISEASE_LABEL, X.FULLY_REPORTED,
  D.DISTRICT_ID, D.IN_CENSUS, D.POPULATION_2023, D.FLOOD2022_POP_EXPOSED_SHARE
FROM WIDE W
CROSS JOIN STAGING.STUDY_CONFIG C
JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT_ID = W.DISTRICT_ID
JOIN ANALYTICS.DIM_DISEASE X  ON X.DISEASE = W.DISEASE;

-- ---------------------------------------------------------------------------
-- KPI_HOTSPOTS: study-year flood-window average >= 1.5x the baseline average, with a
-- real base: baseline average >= DIM_DISEASE.HOTSPOT_MIN_AVG_BASELINE (malaria 200,
-- acute diarrhoea 300, bloody diarrhoea 100, typhoid 35; cholera/AWD and dengue not
-- rated), and at least 7 flood-window weeks reported in each year.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.KPI_HOTSPOTS AS
SELECT
  K.DISTRICT, K.PROVINCE, K.DISEASE,
  K.AVG_WEEKLY_FLOOD_BASELINE, K.AVG_WEEKLY_FLOOD_STUDY, K.PCT_CHANGE_FLOOD, K.RATIO_FLOOD_STUDY_BASELINE,
  K.AVG_WEEKLY_PRE_BASELINE, K.AVG_WEEKLY_PRE_STUDY, K.BASELINE_ADJUSTED_RATIO,
  K.BASELINE_ADJUSTED_RATIO > 1                   AS ABOVE_PRE_FLOOD_TREND,
  K.AVG_WEEKLY_PER_100K_FLOOD_BASELINE, K.AVG_WEEKLY_PER_100K_FLOOD_STUDY,
  K.WEEKS_REPORTED_FLOOD_BASELINE, K.WEEKS_REPORTED_FLOOD_STUDY,
  X.HOTSPOT_MIN_AVG_BASELINE                      AS MIN_AVG_BASELINE_THRESHOLD,
  1.5                                             AS MIN_RATIO_THRESHOLD,
  7                                               AS MIN_WEEKS_REPORTED,
  K.BASELINE_YEAR, K.STUDY_YEAR,
  K.DISEASE_LABEL, K.DISTRICT_ID, K.POPULATION_2023
FROM ANALYTICS.KPI_DISTRICT_CHANGE K
JOIN ANALYTICS.DIM_DISEASE X ON X.DISEASE = K.DISEASE
WHERE X.HOTSPOT_MIN_AVG_BASELINE IS NOT NULL
  AND K.WEEKS_REPORTED_FLOOD_BASELINE >= 7
  AND K.WEEKS_REPORTED_FLOOD_STUDY >= 7
  AND K.AVG_WEEKLY_FLOOD_BASELINE >= X.HOTSPOT_MIN_AVG_BASELINE
  AND K.AVG_WEEKLY_FLOOD_STUDY >= 1.5 * K.AVG_WEEKLY_FLOOD_BASELINE;

-- ---------------------------------------------------------------------------
-- KPI_PEAK_WEEK: peak week per province / district, disease and year (study window).
-- District rows peak on CASES; province rows peak on CASES_PER_REPORTING_DISTRICT,
-- so a week with more districts reporting does not win by default. Ties go to the
-- earlier week. RAIN_PEAK_ISO_WEEK is the wettest week for the same area and year
-- (district: its weather city; province: mean over its districts). FLOOD_REF_WEEK is
-- STUDY_CONFIG.FLOOD_REF_WEEK, the middle of the study year's flood peak, for the lag columns.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.KPI_PEAK_WEEK AS
WITH RAIN_D AS (
  SELECT F.DISTRICT_ID, W.YEAR, W.ISO_WEEK AS RAIN_PEAK_ISO_WEEK, F.RAIN_MM_SUM AS RAIN_PEAK_MM
  FROM ANALYTICS.FACT_WEATHER_WEEKLY F
  JOIN ANALYTICS.DIM_WEEK W ON W.WEEK_ID = F.WEEK_ID
  WHERE W.IS_STUDY_WINDOW AND W.PERIOD IS NOT NULL AND F.RAIN_MM_SUM IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (PARTITION BY F.DISTRICT_ID, W.YEAR
                             ORDER BY F.RAIN_MM_SUM DESC, W.ISO_WEEK) = 1
),
RAIN_P AS (
  SELECT PROVINCE, YEAR, ISO_WEEK AS RAIN_PEAK_ISO_WEEK, RAIN_MM AS RAIN_PEAK_MM
  FROM (
    SELECT D.PROVINCE, W.YEAR, W.ISO_WEEK, AVG(F.RAIN_MM_SUM) AS RAIN_MM
    FROM ANALYTICS.FACT_WEATHER_WEEKLY F
    JOIN ANALYTICS.DIM_WEEK W     ON W.WEEK_ID = F.WEEK_ID
    JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT_ID = F.DISTRICT_ID
    WHERE W.IS_STUDY_WINDOW AND W.PERIOD IS NOT NULL
    GROUP BY 1, 2, 3
  )
  QUALIFY ROW_NUMBER() OVER (PARTITION BY PROVINCE, YEAR ORDER BY RAIN_MM DESC NULLS LAST, ISO_WEEK) = 1
),
PEAK_D AS (
  SELECT 'district' AS GEO_LEVEL, PROVINCE, DISTRICT, DISTRICT_ID, DISEASE, YEAR,
         ISO_WEEK AS PEAK_ISO_WEEK, WEEK_START_DATE AS PEAK_WEEK_START,
         'CASES' AS PEAK_METRIC, CASES AS PEAK_VALUE, CASES_PER_100K AS PEAK_CASES_PER_100K
  FROM ANALYTICS.V_CASES_ENRICHED
  QUALIFY ROW_NUMBER() OVER (PARTITION BY DISTRICT_ID, DISEASE, YEAR ORDER BY CASES DESC, ISO_WEEK) = 1
),
PEAK_P AS (
  SELECT 'province' AS GEO_LEVEL, PROVINCE, NULL::VARCHAR AS DISTRICT, NULL::NUMBER AS DISTRICT_ID,
         DISEASE, YEAR,
         ISO_WEEK AS PEAK_ISO_WEEK, WEEK_START_DATE AS PEAK_WEEK_START,
         'CASES_PER_REPORTING_DISTRICT' AS PEAK_METRIC, CASES_PER_REPORTING_DISTRICT AS PEAK_VALUE,
         CASES_PER_100K_REPORTING_POP AS PEAK_CASES_PER_100K
  FROM ANALYTICS.KPI_WEEKLY_PROVINCE
  QUALIFY ROW_NUMBER() OVER (PARTITION BY PROVINCE, DISEASE, YEAR
                             ORDER BY CASES_PER_REPORTING_DISTRICT DESC NULLS LAST, ISO_WEEK) = 1
)
SELECT
  P.GEO_LEVEL, P.PROVINCE, P.DISTRICT, P.DISEASE, P.YEAR,
  P.PEAK_ISO_WEEK, P.PEAK_WEEK_START, P.PEAK_METRIC, P.PEAK_VALUE, P.PEAK_CASES_PER_100K,
  RD.RAIN_PEAK_ISO_WEEK, RD.RAIN_PEAK_MM,
  P.PEAK_ISO_WEEK - RD.RAIN_PEAK_ISO_WEEK   AS WEEKS_AFTER_RAIN_PEAK,
  C.FLOOD_REF_WEEK                           AS FLOOD_REF_WEEK,
  P.PEAK_ISO_WEEK - C.FLOOD_REF_WEEK         AS WEEKS_AFTER_FLOOD_REF,
  P.DISTRICT_ID
FROM PEAK_D P
CROSS JOIN STAGING.STUDY_CONFIG C
LEFT JOIN RAIN_D RD ON RD.DISTRICT_ID = P.DISTRICT_ID AND RD.YEAR = P.YEAR
UNION ALL
SELECT
  P.GEO_LEVEL, P.PROVINCE, P.DISTRICT, P.DISEASE, P.YEAR,
  P.PEAK_ISO_WEEK, P.PEAK_WEEK_START, P.PEAK_METRIC, P.PEAK_VALUE, P.PEAK_CASES_PER_100K,
  RP.RAIN_PEAK_ISO_WEEK, RP.RAIN_PEAK_MM,
  P.PEAK_ISO_WEEK - RP.RAIN_PEAK_ISO_WEEK,
  C.FLOOD_REF_WEEK,
  P.PEAK_ISO_WEEK - C.FLOOD_REF_WEEK,
  P.DISTRICT_ID
FROM PEAK_P P
CROSS JOIN STAGING.STUDY_CONFIG C
LEFT JOIN RAIN_P RP ON RP.PROVINCE = P.PROVINCE AND RP.YEAR = P.YEAR;

-- ---------------------------------------------------------------------------
-- KPI_REPORTING_COMPLETENESS: districts reporting per province and week
-- (a week with no bulletin shows 0%).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.KPI_REPORTING_COMPLETENESS AS
WITH TOTAL AS (
  SELECT PROVINCE, COUNT(*) AS DISTRICTS_TOTAL FROM ANALYTICS.DIM_DISTRICT GROUP BY 1
),
REP AS (
  SELECT R.WEEK_ID, D.PROVINCE, COUNT(*) AS DISTRICTS_REPORTING
  FROM ANALYTICS.FACT_DISTRICT_REPORTING R
  JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT_ID = R.DISTRICT_ID
  GROUP BY 1, 2
)
SELECT
  T.PROVINCE, W.YEAR, W.PERIOD, W.ISO_WEEK,
  COALESCE(REP.DISTRICTS_REPORTING, 0)                                       AS DISTRICTS_REPORTING,
  T.DISTRICTS_TOTAL,
  ROUND(COALESCE(REP.DISTRICTS_REPORTING, 0) / T.DISTRICTS_TOTAL * 100, 1)   AS COMPLETENESS_PCT,
  W.WEEK_ID, W.ISO_YEAR_WEEK, W.WEEK_START_DATE, W.DATA_NOTE
FROM ANALYTICS.DIM_WEEK W
CROSS JOIN TOTAL T
LEFT JOIN REP ON REP.WEEK_ID = W.WEEK_ID AND REP.PROVINCE = T.PROVINCE
WHERE W.IS_STUDY_WINDOW AND W.PERIOD IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Supporting view for the "Rain vs cases" page: district-week cases with same-week
-- and 2-week-lagged rainfall (vector-borne disease usually lags rain).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW ANALYTICS.V_RAIN_VS_CASES AS
WITH WX AS (
  SELECT F.*, W.YEAR, W.ISO_WEEK,
         LAG(F.RAIN_MM_SUM, 2) OVER (PARTITION BY F.DISTRICT_ID, W.YEAR ORDER BY W.ISO_WEEK) AS RAIN_MM_SUM_LAG2
  FROM ANALYTICS.FACT_WEATHER_WEEKLY F
  JOIN ANALYTICS.DIM_WEEK W ON W.WEEK_ID = F.WEEK_ID
),
CS AS (
  SELECT WEEK_ID, DISTRICT_ID, DISTRICT, PROVINCE,
         SUM(IFF(TRANSMISSION = 'waterborne', CASES, 0))            AS WATERBORNE_CASES,
         SUM(IFF(TRANSMISSION = 'vector-borne', CASES, 0))          AS VECTOR_BORNE_CASES,
         SUM(CASES_PER_100K)                                        AS ALL_CASES_PER_100K  -- NULL if no census population
  FROM ANALYTICS.V_CASES_ENRICHED
  GROUP BY 1, 2, 3, 4
)
SELECT CS.*, WX.YEAR, WX.ISO_WEEK, WX.WEATHER_CITY,
       WX.RAIN_MM_SUM, WX.RAIN_MM_SUM_LAG2, WX.TEMP_MEAN_C, WX.REL_HUMIDITY_MEAN_PCT
FROM CS
JOIN WX ON WX.WEEK_ID = CS.WEEK_ID AND WX.DISTRICT_ID = CS.DISTRICT_ID;

-- ---------------------------------------------------------------------------
-- Read-only access for the Looker Studio Snowflake connector (run once, by hand).
-- SELECT on ANALYTICS views only: no tables, no RAW or STAGING.
-- Views run with their owner's rights, so the reader needs no grant on the tables.
-- Trial accounts are exempt from Snowflake's password sign-in phase-out; on a paid
-- account a password-only user may be blocked, so use key-pair auth or the Sheets export.
-- ---------------------------------------------------------------------------
-- USE ROLE SECURITYADMIN;
-- CREATE ROLE IF NOT EXISTS LOOKER_READER;
-- GRANT USAGE ON WAREHOUSE FLOOD_WH TO ROLE LOOKER_READER;
-- GRANT USAGE ON DATABASE FLOOD_SENTINEL TO ROLE LOOKER_READER;
-- GRANT USAGE ON SCHEMA FLOOD_SENTINEL.ANALYTICS TO ROLE LOOKER_READER;
-- GRANT SELECT ON ALL VIEWS IN SCHEMA FLOOD_SENTINEL.ANALYTICS TO ROLE LOOKER_READER;
-- GRANT SELECT ON FUTURE VIEWS IN SCHEMA FLOOD_SENTINEL.ANALYTICS TO ROLE LOOKER_READER;  -- survives CREATE OR REPLACE
-- CREATE USER IF NOT EXISTS LOOKER_SVC
--   PASSWORD = '<choose-a-long-random-password>'
--   DEFAULT_ROLE = LOOKER_READER
--   DEFAULT_WAREHOUSE = FLOOD_WH
--   DEFAULT_NAMESPACE = FLOOD_SENTINEL.ANALYTICS
--   MUST_CHANGE_PASSWORD = FALSE
--   COMMENT = 'Looker Studio connector, read-only';
-- GRANT ROLE LOOKER_READER TO USER LOOKER_SVC;
-- Optional: cap spend for this warehouse with a resource monitor.
