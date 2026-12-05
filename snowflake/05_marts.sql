-- 05_marts.sql: star schema in ANALYTICS, rebuilt in full from STAGING.
-- Data is small (thousands of rows), so a full rebuild is simpler than MERGE.
-- Grain of FACT_DISEASE_WEEKLY: one row per district x ISO week x disease that IDSR reported.
-- DIM_DISTRICT holds census districts plus STAGING.EXTRA_DISTRICT (Hub, Usta Muhammad),
-- which have NULL population, so every population join below is a LEFT JOIN.

USE ROLE SYSADMIN;
USE WAREHOUSE FLOOD_WH;
USE SCHEMA FLOOD_SENTINEL.ANALYTICS;

CREATE OR REPLACE PROCEDURE ANALYTICS.SP_BUILD_MARTS()
RETURNS VARCHAR
LANGUAGE SQL
EXECUTE AS OWNER
AS
$$
BEGIN
  -- dim_district -------------------------------------------------------------
  CREATE OR REPLACE TABLE ANALYTICS.DIM_DISTRICT AS
  SELECT
    D.DISTRICT_ID, D.DISTRICT, D.PROVINCE, D.DIVISION,
    D.IN_CENSUS, D.CENSUS_PARENT_DISTRICT, D.POPULATION_2023,
    D.WEATHER_CITY, D.WEATHER_CITY_IS_DEFAULT,
    F.POP_EXPOSED_SHARE_AUG AS FLOOD2022_POP_EXPOSED_SHARE
  FROM STAGING.STG_DISTRICTS D
  LEFT JOIN STAGING.STG_FLOODS_2022 F ON F.DISTRICT = D.DISTRICT AND F.PROVINCE = D.PROVINCE;

  -- dim_week: full calendar so missing weeks (e.g. 2025 W46) still appear on charts.
  -- A fixed calendar 2000-2099 (about 5,300 rows), so any study year set in
  -- STAGING.STUDY_CONFIG is covered. Study flags and PERIOD come from STUDY_CONFIG;
  -- notes from STAGING.WEEK_DATA_NOTE.
  CREATE OR REPLACE TABLE ANALYTICS.DIM_WEEK AS
  WITH Y AS (SELECT 1999 + ROW_NUMBER() OVER (ORDER BY SEQ4()) AS YEAR
             FROM TABLE(GENERATOR(ROWCOUNT => 100))),          -- 2000..2099
       W AS (SELECT ROW_NUMBER() OVER (ORDER BY SEQ4()) AS ISO_WEEK
             FROM TABLE(GENERATOR(ROWCOUNT => 53))),
       G AS (SELECT Y.YEAR, W.ISO_WEEK, STAGING.ISO_WEEK_START(Y.YEAR, W.ISO_WEEK) AS WEEK_START_DATE
             FROM Y CROSS JOIN W)
  SELECT
    G.YEAR * 100 + G.ISO_WEEK                                      AS WEEK_ID,
    G.YEAR, G.ISO_WEEK,
    G.YEAR || '-W' || LPAD(G.ISO_WEEK::VARCHAR, 2, '0')            AS ISO_YEAR_WEEK,
    G.WEEK_START_DATE,
    DATEADD(DAY, 6, G.WEEK_START_DATE)                             AS WEEK_END_DATE,
    G.YEAR = C.STUDY_YEAR                                          AS IS_STUDY_YEAR,
    G.YEAR = C.BASELINE_YEAR                                       AS IS_BASELINE_YEAR,
    CASE WHEN G.YEAR = C.STUDY_YEAR    THEN 'study'
         WHEN G.YEAR = C.BASELINE_YEAR THEN 'baseline' END         AS PERIOD,
    G.ISO_WEEK BETWEEN C.STUDY_WEEK_FROM AND C.STUDY_WEEK_TO       AS IS_STUDY_WINDOW,
    G.ISO_WEEK BETWEEN C.PRE_WEEK_FROM   AND C.PRE_WEEK_TO         AS IS_PRE_FLOOD_WINDOW,
    G.ISO_WEEK BETWEEN C.FLOOD_WEEK_FROM AND C.FLOOD_WEEK_TO       AS IS_FLOOD_WINDOW,
    N.NOTE                                                         AS DATA_NOTE
  FROM G
  CROSS JOIN STAGING.STUDY_CONFIG C
  LEFT JOIN STAGING.WEEK_DATA_NOTE N ON N.YEAR = G.YEAR AND N.ISO_WEEK = G.ISO_WEEK
  WHERE YEAROFWEEKISO(G.WEEK_START_DATE) = G.YEAR;  -- drops week 53 in 52-week years

  -- dim_disease --------------------------------------------------------------
  -- HOTSPOT_MIN_AVG_BASELINE: minimum baseline-year flood-window average (cases per
  -- reported week) for KPI_HOTSPOTS. Malaria and acute diarrhoea follow the EDA rule;
  -- bloody diarrhoea and typhoid are set near the 75th percentile of district averages
  -- (set on the 2024 baseline; review them when the baseline year changes).
  -- NULL = not rated (cholera/AWD and dengue are only printed when in the top 10).
  CREATE OR REPLACE TABLE ANALYTICS.DIM_DISEASE AS
  SELECT COLUMN1 AS DISEASE_ID, COLUMN2 AS DISEASE, COLUMN3 AS DISEASE_LABEL,
         COLUMN4 AS TRANSMISSION, COLUMN5 AS FULLY_REPORTED, COLUMN6 AS HOTSPOT_MIN_AVG_BASELINE
  FROM VALUES
    (1, 'malaria',          'Malaria',                       'vector-borne', TRUE,  200),
    (2, 'acute_diarrhoea',  'Acute diarrhoea (non-cholera)', 'waterborne',   TRUE,  300),
    (3, 'bloody_diarrhoea', 'Bloody diarrhoea',              'waterborne',   TRUE,  100),
    (4, 'typhoid',          'Typhoid',                       'waterborne',   TRUE,  35),
    (5, 'cholera_awd',      'Cholera / AWD',                 'waterborne',   FALSE, NULL),
    (6, 'dengue',           'Dengue',                        'vector-borne', FALSE, NULL);

  -- fact_disease_weekly ------------------------------------------------------
  CREATE OR REPLACE TABLE ANALYTICS.FACT_DISEASE_WEEKLY AS
  SELECT
    C.YEAR * 100 + C.ISO_WEEK                                    AS WEEK_ID,
    D.DISTRICT_ID,
    X.DISEASE_ID,
    C.CASES,
    ROUND(C.CASES * 100000 / NULLIF(D.POPULATION_2023, 0)::FLOAT, 4)    AS CASES_PER_100K,  -- NULL if no census row
    C.SOURCE_PDF
  FROM STAGING.STG_IDSR_CASES C
  JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT = C.DISTRICT AND D.PROVINCE = C.PROVINCE
  JOIN ANALYTICS.DIM_DISEASE X ON X.DISEASE = C.DISEASE;

  -- fact_district_reporting (one row per district x week it reported) -------
  CREATE OR REPLACE TABLE ANALYTICS.FACT_DISTRICT_REPORTING AS
  SELECT R.YEAR * 100 + R.ISO_WEEK AS WEEK_ID, D.DISTRICT_ID
  FROM STAGING.STG_IDSR_REPORTING R
  JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT = R.DISTRICT AND D.PROVINCE = R.PROVINCE;

  -- fact_weather_weekly (district grain via mapped weather city) -------------
  CREATE OR REPLACE TABLE ANALYTICS.FACT_WEATHER_WEEKLY AS
  SELECT
    W.YEAR * 100 + W.ISO_WEEK AS WEEK_ID,
    D.DISTRICT_ID,
    W.CITY AS WEATHER_CITY,
    W.PRECIP_MM_SUM, W.RAIN_MM_SUM, W.PRECIP_MM_MAX_DAY,
    W.TEMP_MEAN_C, W.REL_HUMIDITY_MEAN_PCT, W.N_DAYS
  FROM STAGING.STG_WEATHER_WEEKLY W
  JOIN ANALYTICS.DIM_DISTRICT D ON D.WEATHER_CITY = W.CITY;

  -- fact_district_profile (static covariates, one row per district) ----------
  -- Every DIM_DISTRICT row is present; census columns are NULL for extra districts.
  CREATE OR REPLACE TABLE ANALYTICS.FACT_DISTRICT_PROFILE AS
  SELECT
    D.DISTRICT_ID, P.POPULATION_2023, P.POPULATION_2017, P.AREA_SQ_KM,
    ROUND(P.POPULATION_2023 / NULLIF(P.AREA_SQ_KM, 0), 2) AS POP_DENSITY_PER_SQ_KM,
    P.URBAN_PCT, P.LITERACY_RATE_PCT,
    P.HH_DRINKING_WATER_INSIDE_PCT, P.HH_NO_TOILET_PCT,
    D.FLOOD2022_POP_EXPOSED_SHARE
  FROM ANALYTICS.DIM_DISTRICT D
  LEFT JOIN STAGING.STG_DISTRICTS P ON P.DISTRICT_ID = D.DISTRICT_ID;

  RETURN 'marts rebuilt';
END;
$$;

CALL ANALYTICS.SP_BUILD_MARTS();

-- Quick checks
SELECT COUNT(*) AS N, COUNT(DISTINCT DISTRICT_ID) AS DISTRICTS FROM ANALYTICS.FACT_DISEASE_WEEKLY;
SELECT * FROM STAGING.DISTRICT_NAME_UNMATCHED;  -- should be empty
SELECT DISTRICT_ID, COUNT(*) FROM ANALYTICS.DIM_DISTRICT GROUP BY 1 HAVING COUNT(*) > 1;  -- should be empty
-- Districts in IDSR that did not reach the fact table (should be empty):
SELECT DISTINCT C.PROVINCE, C.DISTRICT FROM STAGING.STG_IDSR_CASES C
LEFT JOIN ANALYTICS.DIM_DISTRICT D ON D.DISTRICT = C.DISTRICT AND D.PROVINCE = C.PROVINCE
WHERE D.DISTRICT_ID IS NULL;
