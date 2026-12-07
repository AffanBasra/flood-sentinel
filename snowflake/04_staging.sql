-- 04_staging.sql: typed, cleaned, standardised layer (views + small seed tables).
-- Census 2023 district spellings are the standard for every source.
-- Two new districts with no census row (Hub, Usta Muhammad) are kept under their own
-- names with NULL population (see STAGING.EXTRA_DISTRICT).

USE ROLE SYSADMIN;
USE WAREHOUSE FLOOD_WH;
USE SCHEMA FLOOD_SENTINEL.STAGING;

-- ---------------------------------------------------------------------------
-- Helpers
-- ---------------------------------------------------------------------------
-- Name key: lower case letters only, so "D.I. Khan", "AD (Non- Cholera)" and
-- "AD Non- Cholera)" compare loosely. Non-ASCII letters are dropped too.
CREATE OR REPLACE FUNCTION STAGING.NAME_KEY(S VARCHAR)
RETURNS VARCHAR
AS $$ LOWER(REGEXP_REPLACE(S, '[^A-Za-z]', '')) $$;

-- One province label for every source: 'Sindh', 'Khyber Pakhtunkhwa', 'Balochistan', ...
CREATE OR REPLACE FUNCTION STAGING.PROVINCE_STD(P VARCHAR)
RETURNS VARCHAR
AS $$
  CASE UPPER(TRIM(P))
    WHEN 'KP'                 THEN 'Khyber Pakhtunkhwa'
    WHEN 'KPK'                THEN 'Khyber Pakhtunkhwa'
    WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
    WHEN 'SINDH'              THEN 'Sindh'
    WHEN 'BALOCHISTAN'        THEN 'Balochistan'
    ELSE INITCAP(TRIM(P))
  END
$$;

-- Monday of ISO week W in ISO year Y (week 1 contains 4 January).
CREATE OR REPLACE FUNCTION STAGING.ISO_WEEK_START(Y NUMBER, W NUMBER)
RETURNS DATE
AS $$
  DATEADD(DAY, (W - 1) * 7,
          DATEADD(DAY, 1 - DAYOFWEEKISO(DATE_FROM_PARTS(Y, 1, 4)), DATE_FROM_PARTS(Y, 1, 4)))
$$;

-- ---------------------------------------------------------------------------
-- Study settings: the one place to change years and week windows.
-- To study another flood year, edit this row, re-run this file, then
-- CALL ANALYTICS.SP_BUILD_MARTS(). Every mart and KPI view reads it.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE TABLE STAGING.STUDY_CONFIG AS
SELECT
  2024 AS BASELINE_YEAR,     -- comparison year
  2025 AS STUDY_YEAR,        -- flood year
  22   AS STUDY_WEEK_FROM,   -- ISO weeks shown on charts and in KPI_WEEKLY_PROVINCE
  48   AS STUDY_WEEK_TO,
  22   AS PRE_WEEK_FROM,     -- pre-flood window (KPI_DISTRICT_CHANGE baseline gap)
  27   AS PRE_WEEK_TO,
  28   AS FLOOD_WEEK_FROM,   -- flood window (KPI_DISTRICT_CHANGE, KPI_HOTSPOTS)
  40   AS FLOOD_WEEK_TO,
  36   AS FLOOD_REF_WEEK;    -- middle of the flood peak, for KPI_PEAK_WEEK lags

-- Known gaps in the IDSR series, shown as DIM_WEEK.DATA_NOTE. Add rows as you find them.
CREATE OR REPLACE TABLE STAGING.WEEK_DATA_NOTE (YEAR NUMBER, ISO_WEEK NUMBER, NOTE VARCHAR)
AS SELECT * FROM VALUES
  (2025, 46, 'missing'),     -- broken link on the NIH site
  (2024, 47, 'partial');     -- unusual table layout

-- ---------------------------------------------------------------------------
-- Seed tables (edit and re-run as new spellings appear)
-- ---------------------------------------------------------------------------
-- Raw district name -> census 2023 name. Matching is on STAGING.NAME_KEY(DISTRICT_RAW)
-- within the unified province label, so case, spaces and dots do not matter.
-- DISTRICT_STD = NULL means "not a district, drop the row" (lab rows, split fragments).
-- Names whose key already equals the census key match automatically and need no row;
-- a few are listed anyway for clarity. Source: data/reference/district_map.csv.
CREATE OR REPLACE TABLE STAGING.DISTRICT_NAME_OVERRIDE (
  PROVINCE VARCHAR, DISTRICT_RAW VARCHAR, DISTRICT_STD VARCHAR
) AS SELECT * FROM VALUES
  -- pak_floods_2022 names for districts created after the census table (mapped to the parent district)
  ('Balochistan',        'Lehri',                    'Sibi'),
  ('Balochistan',        'Shaheed Sikandarabad',     'Surab'),
  -- Khyber Pakhtunkhwa
  ('Khyber Pakhtunkhwa', 'D.I. Khan',                'Dera Ismail Khan'),
  ('Khyber Pakhtunkhwa', 'Malakand',                 'Malakand Protected Area'),
  ('Khyber Pakhtunkhwa', 'Chitral Lower',            'Lower Chitral'),
  ('Khyber Pakhtunkhwa', 'Chitral Upper',            'Upper Chitral'),
  ('Khyber Pakhtunkhwa', 'Dir Lower',                'Lower Dir'),
  ('Khyber Pakhtunkhwa', 'Dir Upper',                'Upper Dir'),
  ('Khyber Pakhtunkhwa', 'Abbotat bad',              'Abbottabad'),
  ('Khyber Pakhtunkhwa', 'Battagram',                'Batagram'),
  ('Khyber Pakhtunkhwa', 'Batat gram',               'Batagram'),
  ('Khyber Pakhtunkhwa', 'Kohistan Lower',           'Lower Kohistan'),
  ('Khyber Pakhtunkhwa', 'Kohistan Upper',           'Upper Kohistan'),
  ('Khyber Pakhtunkhwa', 'Kolai Palas',              'Kolai Palas Kohistan'),
  ('Khyber Pakhtunkhwa', 'L & C Kurram',             'Kurram'),
  ('Khyber Pakhtunkhwa', 'Upper Kurram',             'Kurram'),
  ('Khyber Pakhtunkhwa', 'NWA',                      'North Waziristan'),
  ('Khyber Pakhtunkhwa', 'Hangue',                   'Hangu'),
  ('Khyber Pakhtunkhwa', 'South Waziristan (Lower)', 'South Waziristan'),
  ('Khyber Pakhtunkhwa', 'South Waziristan (Upper)', 'South Waziristan'),
  ('Khyber Pakhtunkhwa', 'SW (L)',                   'South Waziristan'),
  ('Khyber Pakhtunkhwa', 'SWA',                      'South Waziristan'),
  ('Khyber Pakhtunkhwa', 'SWU',                      'South Waziristan'),
  ('Khyber Pakhtunkhwa', 'Tor Ghar',                 'Torghar'),
  ('Khyber Pakhtunkhwa', 'SD Peshawar',              NULL),
  ('Khyber Pakhtunkhwa', 'SD Tank',                  NULL),
  ('Khyber Pakhtunkhwa', '(Lower)',                  NULL),
  ('Khyber Pakhtunkhwa', '(Upper)',                  NULL),
  -- Sindh
  ('Sindh',              'Matai ri',                 'Matiari'),             -- pdf text glitch
  ('Sindh',              'Nawabshah',                'Shaheed Benazirabad'),
  ('Sindh',              'Shaheed',                  'Shaheed Benazirabad'),
  ('Sindh',              'Benazirabad',              'Shaheed Benazirabad'),
  ('Sindh',              'Kamber',                   'Kambar Shahdad Kot'),
  ('Sindh',              'Naushero Feroze',          'Naushahro Feroze'),
  ('Sindh',              'Naushero',                 'Naushahro Feroze'),
  ('Sindh',              'Feroze',                   'Naushahro Feroze'),
  ('Sindh',              'Mirpurkhas',               'Mirpur Khas'),
  ('Sindh',              'Umerkot',                  'Umer Kot'),
  ('Sindh',              'Thatat',                   'Thatta'),
  ('Sindh',              'ThaƩa',                    'Thatta'),        -- font glyph glitch
  ('Sindh',              'Central',                  'Karachi Central'),
  ('Sindh',              'West',                     'Karachi West'),
  ('Sindh',              'Central Karachi',          'Karachi Central'),
  ('Sindh',              'East Karachi',             'Karachi East'),
  ('Sindh',              'South Karachi',            'Karachi South'),
  ('Sindh',              'West Karachi',             'Karachi West'),
  ('Sindh',              'Karachi Keamari',          'Keamari'),
  ('Sindh',              'Kemari',                   'Keamari'),
  ('Sindh',              'Karachi Kemari',           'Keamari'),
  ('Sindh',              'Karachi Korangi',          'Korangi'),
  ('Sindh',              'Korangi Karachi',          'Korangi'),
  ('Sindh',              'Karachi Malir',            'Malir'),
  ('Sindh',              'Malir Karachi',            'Malir'),
  ('Sindh',              'Karachi',                  NULL),
  ('Sindh',              'Sindh Labs',               NULL),
  ('Sindh',              'Sindh Private TCH',        NULL),
  ('Sindh',              'Tando',                    NULL),
  ('Sindh',              'Tando Allahyar Tando Muhammad Khan', NULL),
  -- Balochistan
  ('Balochistan',        'Dera Bugti (South)',       'Dera Bugti'),          -- part of one census district
  ('Balochistan',        'Dera Bugt i (South)',      'Dera Bugti'),
  ('Balochistan',        'DBS',                      'Dera Bugti'),
  ('Balochistan',        'Tump',                     'Kech'),                -- tehsil of Kech
  ('Balochistan',        'Bashore',                  'Pishin'),              -- Barshore tehsil; census 2023 parent
  ('Balochistan',        'Quetat',                   'Quetta'),
  ('Balochistan',        'QueƩa',                    'Quetta'),        -- font glyph glitch
  ('Balochistan',        'Kachhi (Bolan)',           'Kachhi'),
  ('Balochistan',        '(Bolan)',                  'Kachhi'),
  ('Balochistan',        'Kech (Turbat)',            'Kech'),
  ('Balochistan',        'Turbat',                   'Kech'),
  ('Balochistan',        'Lasbella',                 'Lasbela'),
  ('Balochistan',        'Naseerabad',               'Nasirabad'),
  ('Balochistan',        'Jafaf rabad',              'Jaffarabad'),
  ('Balochistan',        'Sohbat pur',               'Sohbatpur'),
  ('Balochistan',        'Qilla Abdullah',           'Killa Abdullah'),
  ('Balochistan',        'Qilla Saifullah',          'Killa Saifullah'),
  ('Balochistan',        'Hub',                      'Hub'),           -- new district, see EXTRA_DISTRICT
  ('Balochistan',        'Usta Muhammad',            'Usta Muhammad'), -- new district, see EXTRA_DISTRICT
  ('Balochistan',        'Usta',                     'Usta Muhammad');

-- Districts that IDSR reports but census 2023 does not list separately.
-- They keep their own row in DIM_DISTRICT with NULL population, so per-100k rates
-- are NULL for them. Their population is still inside the parent census district.
-- DISTRICT_ID is a made-up code far above the census codes.
CREATE OR REPLACE TABLE STAGING.EXTRA_DISTRICT (
  DISTRICT_ID NUMBER, PROVINCE VARCHAR, DISTRICT VARCHAR, CENSUS_PARENT_DISTRICT VARCHAR
) AS SELECT * FROM VALUES
  (9900001, 'Balochistan', 'Hub',           'Lasbela'),
  (9900002, 'Balochistan', 'Usta Muhammad', 'Jaffarabad');

-- Disease label -> standard disease key. Matching is on STAGING.NAME_KEY(label), so
-- 'AD (Non- Cholera)', 'AD (non- cholera)' and 'AD Non- Cholera)' all become 'adnoncholera'.
-- Labels with no row here (ILI, TB, SARI, Dog Bite, ...) are out of scope and dropped.
-- The standard keys themselves are listed too, in case the CSV already holds them.
CREATE OR REPLACE TABLE STAGING.DISEASE_ALIAS (DISEASE_ALIAS VARCHAR, DISEASE VARCHAR)
AS SELECT * FROM VALUES
  ('malaria',                       'malaria'),
  ('suspected malaria',             'malaria'),
  ('ad (non-cholera)',              'acute_diarrhoea'),     -- key adnoncholera
  ('ad non-cholera',                'acute_diarrhoea'),
  ('acute diarrhea (non-cholera)',  'acute_diarrhoea'),
  ('acute diarrhoea (non-cholera)', 'acute_diarrhoea'),
  ('acute_diarrhoea',               'acute_diarrhoea'),
  ('b. diarrhea',                   'bloody_diarrhoea'),    -- key bdiarrhea
  ('b. diarrhoea',                  'bloody_diarrhoea'),
  ('bd',                            'bloody_diarrhoea'),
  ('bloody diarrhea',               'bloody_diarrhoea'),
  ('bloody diarrhoea',              'bloody_diarrhoea'),
  ('bloody_diarrhoea',              'bloody_diarrhoea'),
  ('typhoid',                       'typhoid'),
  ('suspected typhoid',             'typhoid'),
  ('enteric fever',                 'typhoid'),
  ('awd (s. cholera)',              'cholera_awd'),         -- key awdscholera
  ('awd (suspected cholera)',       'cholera_awd'),
  ('acute watery diarrhea',         'cholera_awd'),
  ('cholera',                       'cholera_awd'),
  ('cholera_awd',                   'cholera_awd'),
  ('dengue',                        'dengue'),
  ('d. fever',                      'dengue'),
  ('dengue fever',                  'dengue');

-- Same table keyed for joins: one row per key. CHECK: N_DISEASES must be 1 everywhere.
CREATE OR REPLACE VIEW STAGING.DISEASE_ALIAS_KEY AS
SELECT STAGING.NAME_KEY(DISEASE_ALIAS) AS DISEASE_KEY,
       MIN(DISEASE)                     AS DISEASE,
       COUNT(DISTINCT DISEASE)          AS N_DISEASES
FROM STAGING.DISEASE_ALIAS
GROUP BY 1;

-- District to nearest pakdata weather city (pakdata weather covers 16 cities only).
-- Districts not listed fall back to a province default in STG_DISTRICTS.
CREATE OR REPLACE TABLE STAGING.DISTRICT_WEATHER_CITY (DISTRICT VARCHAR, WEATHER_CITY VARCHAR)
AS SELECT * FROM VALUES
  ('Karachi Central','Karachi'), ('Karachi East','Karachi'), ('Karachi South','Karachi'),
  ('Karachi West','Karachi'), ('Keamari','Karachi'), ('Korangi','Karachi'), ('Malir','Karachi'),
  ('Hub','Karachi'),
  ('Hyderabad','Hyderabad'), ('Jamshoro','Hyderabad'), ('Matiari','Hyderabad'),
  ('Sukkur','Sukkur'), ('Khairpur','Sukkur'), ('Shikarpur','Sukkur'), ('Ghotki','Sukkur'),
  ('Larkana','Sukkur'), ('Jacobabad','Sukkur'),
  ('Peshawar','Peshawar'), ('Charsadda','Peshawar'), ('Nowshera','Peshawar'), ('Mardan','Peshawar'),
  ('Dera Ismail Khan','Dera Ismail Khan'), ('Tank','Dera Ismail Khan'), ('Lakki Marwat','Dera Ismail Khan'),
  ('Quetta','Quetta'), ('Pishin','Quetta'), ('Mastung','Quetta'),
  ('Gwadar','Gwadar'), ('Kech','Gwadar');

-- ---------------------------------------------------------------------------
-- Census (typed, 3 study provinces, latest load only)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW STAGING.STG_CENSUS_DISTRICTS AS
SELECT
  TRY_TO_NUMBER(DISTRICT_CODE)                  AS DISTRICT_ID,
  STAGING.PROVINCE_STD(PROVINCE)                AS PROVINCE,
  TRIM(DIVISION)                                AS DIVISION,
  TRIM(DISTRICT)                                AS DISTRICT,
  STAGING.NAME_KEY(DISTRICT)                    AS NAME_KEY,
  TRY_TO_NUMBER(AREA_SQ_KM)                     AS AREA_SQ_KM,
  TRY_TO_NUMBER(POPULATION_2023)                AS POPULATION_2023,
  TRY_TO_NUMBER(POPULATION_2017)                AS POPULATION_2017,
  TRY_TO_DOUBLE(URBAN_PCT)                      AS URBAN_PCT,
  TRY_TO_DOUBLE(LITERACY_RATE_PCT)              AS LITERACY_RATE_PCT,
  TRY_TO_DOUBLE(HH_DRINKING_WATER_INSIDE_PCT)   AS HH_DRINKING_WATER_INSIDE_PCT,
  TRY_TO_DOUBLE(HH_NO_TOILET_PCT)               AS HH_NO_TOILET_PCT
FROM RAW.PAK_CENSUS_DISTRICTS
WHERE STAGING.PROVINCE_STD(PROVINCE) IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
QUALIFY ROW_NUMBER() OVER (PARTITION BY DISTRICT_CODE ORDER BY _LOADED_AT DESC) = 1;

-- All districts used in the marts: census districts plus EXTRA_DISTRICT rows
-- (population columns NULL for the extras).
CREATE OR REPLACE VIEW STAGING.STG_DISTRICTS AS
WITH ALL_DISTRICTS AS (
  SELECT DISTRICT_ID, PROVINCE, DIVISION, DISTRICT, NAME_KEY,
         AREA_SQ_KM, POPULATION_2023, POPULATION_2017, URBAN_PCT, LITERACY_RATE_PCT,
         HH_DRINKING_WATER_INSIDE_PCT, HH_NO_TOILET_PCT,
         TRUE AS IN_CENSUS, NULL::VARCHAR AS CENSUS_PARENT_DISTRICT
  FROM STAGING.STG_CENSUS_DISTRICTS
  UNION ALL
  SELECT E.DISTRICT_ID, E.PROVINCE, NULL::VARCHAR, E.DISTRICT, STAGING.NAME_KEY(E.DISTRICT),
         NULL::NUMBER, NULL::NUMBER, NULL::NUMBER, NULL::FLOAT, NULL::FLOAT,
         NULL::FLOAT, NULL::FLOAT,
         FALSE, E.CENSUS_PARENT_DISTRICT
  FROM STAGING.EXTRA_DISTRICT E
  WHERE NOT EXISTS (SELECT 1 FROM STAGING.STG_CENSUS_DISTRICTS C
                    WHERE C.PROVINCE = E.PROVINCE AND C.NAME_KEY = STAGING.NAME_KEY(E.DISTRICT))
)
SELECT
  A.*,
  COALESCE(W.WEATHER_CITY,
           CASE A.PROVINCE WHEN 'Sindh' THEN 'Hyderabad'
                           WHEN 'Khyber Pakhtunkhwa' THEN 'Peshawar'
                           WHEN 'Balochistan' THEN 'Quetta' END) AS WEATHER_CITY,
  W.WEATHER_CITY IS NULL                                         AS WEATHER_CITY_IS_DEFAULT
FROM ALL_DISTRICTS A
LEFT JOIN STAGING.DISTRICT_WEATHER_CITY W ON W.DISTRICT = A.DISTRICT;

-- ---------------------------------------------------------------------------
-- IDSR cases: typed, latest load per file, province labels unified
-- ---------------------------------------------------------------------------
-- If a file is reloaded (changed in S3, or FORCE = TRUE), keep only its latest load.
-- A 10 minute tolerance guards against _LOADED_AT differing slightly inside one load.
CREATE OR REPLACE VIEW STAGING.STG_IDSR_TYPED AS
SELECT
  TRY_TO_NUMBER(YEAR)              AS YEAR,
  TRY_TO_NUMBER(EPI_WEEK)          AS ISO_WEEK,
  STAGING.PROVINCE_STD(PROVINCE)   AS PROVINCE,
  TRIM(DISTRICT)                   AS DISTRICT_RAW,
  LOWER(TRIM(DISEASE))             AS DISEASE_ALIAS,
  STAGING.NAME_KEY(DISEASE)        AS DISEASE_KEY,
  TRY_TO_NUMBER(CASES)             AS CASES,     -- 'NR', '-' and blanks become NULL
  SOURCE_PDF,
  _SOURCE_FILE,
  _LOADED_AT
FROM RAW.IDSR_CASES
QUALIFY _LOADED_AT >= MAX(_LOADED_AT) OVER (PARTITION BY _SOURCE_FILE) - INTERVAL '10 MINUTE';

-- Review: disease labels that map to nothing (out-of-scope ones like ILI, TB are expected here).
CREATE OR REPLACE VIEW STAGING.DISEASE_ALIAS_UNMATCHED AS
SELECT T.DISEASE_ALIAS, T.DISEASE_KEY, COUNT(*) AS N_ROWS, SUM(T.CASES) AS CASES
FROM STAGING.STG_IDSR_TYPED T
LEFT JOIN STAGING.DISEASE_ALIAS_KEY A ON A.DISEASE_KEY = T.DISEASE_KEY
WHERE A.DISEASE_KEY IS NULL
GROUP BY 1, 2
ORDER BY N_ROWS DESC;

-- ---------------------------------------------------------------------------
-- District name map: every raw district name (IDSR + floods) -> standard name
-- ---------------------------------------------------------------------------
-- One row per (SOURCE, PROVINCE, DISTRICT_RAW). Override keys are grouped first so
-- two spellings with the same key (e.g. 'D.I. Khan', 'DI Khan') cannot duplicate rows.
CREATE OR REPLACE VIEW STAGING.DISTRICT_NAME_MAP AS
WITH RAW_NAMES AS (
  SELECT DISTINCT PROVINCE, DISTRICT_RAW, 'idsr' AS SOURCE
  FROM STAGING.STG_IDSR_TYPED WHERE DISTRICT_RAW IS NOT NULL
  UNION
  SELECT DISTINCT STAGING.PROVINCE_STD(PROVINCE), TRIM(DISTRICT), 'floods_2022'
  FROM RAW.PAK_FLOODS_2022 WHERE DISTRICT IS NOT NULL
),
OVR AS (
  SELECT PROVINCE, STAGING.NAME_KEY(DISTRICT_RAW) AS RAW_KEY,
         MAX(DISTRICT_STD) AS DISTRICT_STD           -- NULL only if every row says drop
  FROM STAGING.DISTRICT_NAME_OVERRIDE
  GROUP BY 1, 2
),
CEN AS (
  SELECT PROVINCE, NAME_KEY, MIN(DISTRICT) AS DISTRICT
  FROM STAGING.STG_DISTRICTS
  GROUP BY 1, 2
)
SELECT
  R.SOURCE, R.PROVINCE, R.DISTRICT_RAW,
  IFF(O.RAW_KEY IS NOT NULL, O.DISTRICT_STD, C.DISTRICT) AS DISTRICT_STD,
  CASE WHEN O.RAW_KEY IS NOT NULL AND O.DISTRICT_STD IS NULL THEN 'dropped'
       WHEN O.RAW_KEY IS NOT NULL THEN 'manual'
       WHEN C.DISTRICT IS NOT NULL THEN 'auto'
       ELSE 'unmatched' END                              AS MATCH_METHOD
FROM RAW_NAMES R
LEFT JOIN OVR O
  ON O.PROVINCE = R.PROVINCE AND O.RAW_KEY = STAGING.NAME_KEY(R.DISTRICT_RAW)
LEFT JOIN CEN C
  ON C.PROVINCE = R.PROVINCE AND C.NAME_KEY = STAGING.NAME_KEY(R.DISTRICT_RAW);

-- Review this after every load; add rows to DISTRICT_NAME_OVERRIDE until empty.
-- Also catches overrides that point at a name missing from census + EXTRA_DISTRICT.
CREATE OR REPLACE VIEW STAGING.DISTRICT_NAME_UNMATCHED AS
SELECT M.*,
       IFF(M.MATCH_METHOD = 'unmatched', 'no census match', 'override target not in STG_DISTRICTS') AS ISSUE
FROM STAGING.DISTRICT_NAME_MAP M
WHERE M.PROVINCE IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
  AND (M.MATCH_METHOD = 'unmatched'
       OR (M.MATCH_METHOD = 'manual'
           AND NOT EXISTS (SELECT 1 FROM STAGING.STG_DISTRICTS D
                           WHERE D.PROVINCE = M.PROVINCE AND D.DISTRICT = M.DISTRICT_STD)));

-- ---------------------------------------------------------------------------
-- Clean district-week-disease table (long). Missing row = not reported that week.
-- Rows that map to the same district (Kurram parts, South Waziristan parts) are summed.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW STAGING.STG_IDSR_CASES AS
SELECT
  T.YEAR,
  T.ISO_WEEK,
  T.YEAR || '-W' || LPAD(T.ISO_WEEK::VARCHAR, 2, '0')       AS ISO_YEAR_WEEK,
  STAGING.ISO_WEEK_START(T.YEAR, T.ISO_WEEK)                AS WEEK_START_DATE,
  T.PROVINCE,
  M.DISTRICT_STD                                            AS DISTRICT,
  A.DISEASE,
  SUM(T.CASES)                                              AS CASES,
  MAX(T.SOURCE_PDF)                                         AS SOURCE_PDF
FROM STAGING.STG_IDSR_TYPED T
JOIN STAGING.DISTRICT_NAME_MAP M
  ON M.SOURCE = 'idsr' AND M.PROVINCE = T.PROVINCE AND M.DISTRICT_RAW = T.DISTRICT_RAW
JOIN STAGING.DISEASE_ALIAS_KEY A                    -- inner join drops out-of-scope diseases
  ON A.DISEASE_KEY = T.DISEASE_KEY
WHERE M.DISTRICT_STD IS NOT NULL
  AND T.CASES >= 0
  AND T.YEAR IS NOT NULL AND T.ISO_WEEK BETWEEN 1 AND 53
  AND T.PROVINCE IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
GROUP BY 1, 2, 3, 4, 5, 6, 7;

-- Which districts reported in each week (any disease with a number, in scope or not).
-- Basis for reporting completeness and per-reporting-district rates.
CREATE OR REPLACE VIEW STAGING.STG_IDSR_REPORTING AS
SELECT DISTINCT T.YEAR, T.ISO_WEEK, T.PROVINCE, M.DISTRICT_STD AS DISTRICT
FROM STAGING.STG_IDSR_TYPED T
JOIN STAGING.DISTRICT_NAME_MAP M
  ON M.SOURCE = 'idsr' AND M.PROVINCE = T.PROVINCE AND M.DISTRICT_RAW = T.DISTRICT_RAW
WHERE M.DISTRICT_STD IS NOT NULL
  AND T.CASES IS NOT NULL
  AND T.YEAR IS NOT NULL AND T.ISO_WEEK BETWEEN 1 AND 53
  AND T.PROVINCE IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan');

-- Wide version (one column per disease) for quick checks and BI tables.
CREATE OR REPLACE VIEW STAGING.STG_IDSR_CASES_WIDE AS
SELECT *
FROM (SELECT YEAR, ISO_WEEK, PROVINCE, DISTRICT, DISEASE, CASES FROM STAGING.STG_IDSR_CASES)
PIVOT (SUM(CASES) FOR DISEASE IN
  ('malaria', 'acute_diarrhoea', 'bloody_diarrhoea', 'typhoid', 'cholera_awd', 'dengue'))
  AS P (YEAR, ISO_WEEK, PROVINCE, DISTRICT,
        MALARIA, ACUTE_DIARRHOEA, BLOODY_DIARRHOEA, TYPHOID, CHOLERA_AWD, DENGUE);

-- ---------------------------------------------------------------------------
-- Weather: daily city data -> ISO week
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW STAGING.STG_WEATHER_WEEKLY AS
WITH D AS (
  SELECT TRY_TO_DATE(DATE) AS D, TRIM(CITY) AS CITY, STAGING.PROVINCE_STD(PROVINCE) AS PROVINCE,
         TRY_TO_DOUBLE(PRECIP_MM) AS PRECIP_MM, TRY_TO_DOUBLE(RAIN_MM) AS RAIN_MM,
         TRY_TO_DOUBLE(TEMP_MEAN_C) AS TEMP_MEAN_C,
         TRY_TO_DOUBLE(REL_HUMIDITY_MEAN_PCT) AS REL_HUMIDITY_MEAN_PCT
  FROM RAW.PAK_WEATHER
  WHERE STAGING.PROVINCE_STD(PROVINCE) IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
  QUALIFY ROW_NUMBER() OVER (PARTITION BY TRIM(CITY), DATE ORDER BY _LOADED_AT DESC) = 1
)
SELECT
  CITY, PROVINCE,
  YEAROFWEEKISO(D)                 AS YEAR,
  WEEKISO(D)                       AS ISO_WEEK,
  SUM(PRECIP_MM)                   AS PRECIP_MM_SUM,
  SUM(RAIN_MM)                     AS RAIN_MM_SUM,
  MAX(PRECIP_MM)                   AS PRECIP_MM_MAX_DAY,
  AVG(TEMP_MEAN_C)                 AS TEMP_MEAN_C,
  AVG(REL_HUMIDITY_MEAN_PCT)       AS REL_HUMIDITY_MEAN_PCT,
  COUNT(*)                         AS N_DAYS
FROM D
WHERE D IS NOT NULL                -- all years: the KPI views pick theirs from STUDY_CONFIG
GROUP BY 1, 2, 3, 4;

-- ---------------------------------------------------------------------------
-- 2022 flood exposure, names standardised
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW STAGING.STG_FLOODS_2022 AS
SELECT
  M.DISTRICT_STD                                 AS DISTRICT,
  M.PROVINCE,
  TRY_TO_DOUBLE(F.FLOOD_EXTENT_AUG01_31_KM2)     AS FLOOD_EXTENT_AUG_KM2,
  TRY_TO_NUMBER(F.POP_EXPOSED_AUG01_31)          AS POP_EXPOSED_AUG,
  TRY_TO_DOUBLE(F.POP_EXPOSED_SHARE_AUG01_31)    AS POP_EXPOSED_SHARE_AUG
FROM RAW.PAK_FLOODS_2022 F
JOIN STAGING.DISTRICT_NAME_MAP M
  ON M.SOURCE = 'floods_2022' AND M.PROVINCE = STAGING.PROVINCE_STD(F.PROVINCE)
 AND M.DISTRICT_RAW = TRIM(F.DISTRICT)
WHERE M.DISTRICT_STD IS NOT NULL
-- A newer district mapped to its parent (Lehri -> Sibi) gives two rows for one district:
-- keep the parent's own row, so the result does not depend on row order.
QUALIFY ROW_NUMBER() OVER (
  PARTITION BY M.PROVINCE, M.DISTRICT_STD
  ORDER BY F._LOADED_AT DESC,
           IFF(STAGING.NAME_KEY(F.DISTRICT) = STAGING.NAME_KEY(M.DISTRICT_STD), 0, 1),
           F.DISTRICT) = 1;

-- ---------------------------------------------------------------------------
-- Checks (run after a load; each should return 0 rows)
-- ---------------------------------------------------------------------------
-- SELECT * FROM STAGING.DISTRICT_NAME_UNMATCHED;
-- SELECT * FROM STAGING.DISEASE_ALIAS_KEY WHERE N_DISEASES > 1;
-- SELECT COUNT(*) AS N_FOUND FROM STAGING.DISEASE_ALIAS_KEY   -- expect 6
--   WHERE DISEASE_KEY IN ('adnoncholera','bdiarrhea','awdscholera','malaria','typhoid','dengue');
-- SELECT * FROM STAGING.DISEASE_ALIAS_UNMATCHED;  -- expect only out-of-scope labels
