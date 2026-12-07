-- 01_staging.sql: Athena (Trino) version of snowflake/04_staging.sql, as views in the
-- flood_sentinel database over the curated Parquet tables (infra/lake.yaml).
-- Run by `python main.py athena` (athena/run.py), in order: 01, 02, 03.
--
-- Differences from Snowflake, all forced by Athena:
--   * Athena SQL has no user-defined functions, so NAME_KEY, PROVINCE_STD and ISO_WEEK_START are
--     written inline: name key = lower(regexp_replace(x, '[^A-Za-z]', '')).
--   * Seed tables are views over VALUES (no INSERT into a view). Their rows must equal
--     the Snowflake seed rows; tests/test_athena.py checks that.
--   * Reference tables hold text (like Snowflake RAW), typed here with try_cast.
--     Blank cells are '' rather than NULL; try_cast('' AS double) is NULL.
--   * The curated tables hold one copy of each file, so there is no "latest load" filter.

-- ---------------------------------------------------------------------------
-- Study settings: the one place to change years and week windows (same as Snowflake).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW study_config AS
SELECT * FROM (VALUES
  (2024, 2025, 22, 48, 22, 27, 28, 40, 36)
) AS t (baseline_year, study_year, study_week_from, study_week_to,
        pre_week_from, pre_week_to, flood_week_from, flood_week_to, flood_ref_week);

-- Known gaps in the IDSR series, shown as dim_week.data_note.
CREATE OR REPLACE VIEW week_data_note AS
SELECT * FROM (VALUES
  (2025, 46, 'missing'),     -- broken link on the NIH site
  (2024, 47, 'partial')
) AS t (year, iso_week, note);

-- ---------------------------------------------------------------------------
-- Seed data (copied from snowflake/04_staging.sql; a test keeps them equal)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW district_name_override AS
SELECT * FROM (VALUES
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
  ('Balochistan',        'Usta',                     'Usta Muhammad')
) AS t (province, district_raw, district_std);

CREATE OR REPLACE VIEW extra_district AS
SELECT * FROM (VALUES
  (9900001, 'Balochistan', 'Hub',           'Lasbela'),
  (9900002, 'Balochistan', 'Usta Muhammad', 'Jaffarabad')
) AS t (district_id, province, district, census_parent_district);

CREATE OR REPLACE VIEW disease_alias AS
SELECT * FROM (VALUES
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
  ('dengue fever',                  'dengue')
) AS t (disease_alias, disease);

-- One row per key. CHECK: n_diseases must be 1 everywhere.
CREATE OR REPLACE VIEW disease_alias_key AS
SELECT lower(regexp_replace(disease_alias, '[^A-Za-z]', '')) AS disease_key,
       min(disease)                                          AS disease,
       count(DISTINCT disease)                               AS n_diseases
FROM disease_alias
GROUP BY 1;

CREATE OR REPLACE VIEW district_weather_city AS
SELECT * FROM (VALUES
  ('Karachi Central','Karachi'), ('Karachi East','Karachi'), ('Karachi South','Karachi'),
  ('Karachi West','Karachi'), ('Keamari','Karachi'), ('Korangi','Karachi'), ('Malir','Karachi'),
  ('Hub','Karachi'),
  ('Hyderabad','Hyderabad'), ('Jamshoro','Hyderabad'), ('Matiari','Hyderabad'),
  ('Sukkur','Sukkur'), ('Khairpur','Sukkur'), ('Shikarpur','Sukkur'), ('Ghotki','Sukkur'),
  ('Larkana','Sukkur'), ('Jacobabad','Sukkur'),
  ('Peshawar','Peshawar'), ('Charsadda','Peshawar'), ('Nowshera','Peshawar'), ('Mardan','Peshawar'),
  ('Dera Ismail Khan','Dera Ismail Khan'), ('Tank','Dera Ismail Khan'), ('Lakki Marwat','Dera Ismail Khan'),
  ('Quetta','Quetta'), ('Pishin','Quetta'), ('Mastung','Quetta'),
  ('Gwadar','Gwadar'), ('Kech','Gwadar')
) AS t (district, weather_city);

-- ---------------------------------------------------------------------------
-- Census (typed, 3 study provinces)
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg_census_districts AS
WITH c AS (
  SELECT
    try_cast(district_code AS bigint)                     AS district_id,
    CASE upper(trim(province))
      WHEN 'KP' THEN 'Khyber Pakhtunkhwa' WHEN 'KPK' THEN 'Khyber Pakhtunkhwa'
      WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
      WHEN 'SINDH' THEN 'Sindh' WHEN 'BALOCHISTAN' THEN 'Balochistan'
      ELSE trim(province) END                             AS province,
    nullif(trim(division), '')                            AS division,
    trim(district)                                        AS district,
    try_cast(area_sq_km AS double)                        AS area_sq_km,
    try_cast(population_2023 AS bigint)                   AS population_2023,
    try_cast(population_2017 AS bigint)                   AS population_2017,
    try_cast(urban_pct AS double)                         AS urban_pct,
    try_cast(literacy_rate_pct AS double)                 AS literacy_rate_pct,
    try_cast(hh_drinking_water_inside_pct AS double)      AS hh_drinking_water_inside_pct,
    try_cast(hh_no_toilet_pct AS double)                  AS hh_no_toilet_pct
  FROM pak_census_districts
)
SELECT district_id, province, division, district,
       lower(regexp_replace(district, '[^A-Za-z]', ''))   AS name_key,
       area_sq_km, population_2023, population_2017, urban_pct, literacy_rate_pct,
       hh_drinking_water_inside_pct, hh_no_toilet_pct
FROM c
WHERE province IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan');

-- All districts used in the marts: census districts plus extra_district rows.
CREATE OR REPLACE VIEW stg_districts AS
WITH all_districts AS (
  SELECT district_id, province, division, district, name_key,
         area_sq_km, population_2023, population_2017, urban_pct, literacy_rate_pct,
         hh_drinking_water_inside_pct, hh_no_toilet_pct,
         true AS in_census, CAST(NULL AS varchar) AS census_parent_district
  FROM stg_census_districts
  UNION ALL
  SELECT CAST(e.district_id AS bigint), e.province, CAST(NULL AS varchar), e.district,
         lower(regexp_replace(e.district, '[^A-Za-z]', '')),
         CAST(NULL AS double), CAST(NULL AS bigint), CAST(NULL AS bigint), CAST(NULL AS double),
         CAST(NULL AS double), CAST(NULL AS double), CAST(NULL AS double),
         false, e.census_parent_district
  FROM extra_district e
  WHERE NOT EXISTS (SELECT 1 FROM stg_census_districts c
                    WHERE c.province = e.province
                      AND c.name_key = lower(regexp_replace(e.district, '[^A-Za-z]', '')))
)
SELECT
  a.*,
  coalesce(w.weather_city,
           CASE a.province WHEN 'Sindh' THEN 'Hyderabad'
                           WHEN 'Khyber Pakhtunkhwa' THEN 'Peshawar'
                           WHEN 'Balochistan' THEN 'Quetta' END) AS weather_city,
  w.weather_city IS NULL                                         AS weather_city_is_default
FROM all_districts a
LEFT JOIN district_weather_city w ON w.district = a.district;

-- ---------------------------------------------------------------------------
-- IDSR cases: province labels unified, name keys added
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg_idsr_typed AS
SELECT
  year,
  epi_week                                                AS iso_week,
  CASE upper(trim(province))
    WHEN 'KP' THEN 'Khyber Pakhtunkhwa' WHEN 'KPK' THEN 'Khyber Pakhtunkhwa'
    WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
    WHEN 'SINDH' THEN 'Sindh' WHEN 'BALOCHISTAN' THEN 'Balochistan'
    ELSE trim(province) END                               AS province,
  trim(district)                                          AS district_raw,
  lower(trim(disease))                                    AS disease_alias,
  lower(regexp_replace(disease, '[^A-Za-z]', ''))         AS disease_key,
  cases,
  source_pdf
FROM idsr_cases;

-- Review: disease labels that map to nothing (out-of-scope ones like ILI, TB are expected).
CREATE OR REPLACE VIEW disease_alias_unmatched AS
SELECT t.disease_alias, t.disease_key, count(*) AS n_rows, sum(t.cases) AS cases
FROM stg_idsr_typed t
LEFT JOIN disease_alias_key a ON a.disease_key = t.disease_key
WHERE a.disease_key IS NULL
GROUP BY 1, 2;

-- ---------------------------------------------------------------------------
-- District name map: every raw district name (IDSR + floods) -> standard name
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW district_name_map AS
WITH raw_names AS (
  SELECT DISTINCT province, district_raw, 'idsr' AS source
  FROM stg_idsr_typed WHERE district_raw IS NOT NULL
  UNION
  SELECT DISTINCT
    CASE upper(trim(province))
      WHEN 'KP' THEN 'Khyber Pakhtunkhwa' WHEN 'KPK' THEN 'Khyber Pakhtunkhwa'
      WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
      WHEN 'SINDH' THEN 'Sindh' WHEN 'BALOCHISTAN' THEN 'Balochistan'
      ELSE trim(province) END,
    trim(district), 'floods_2022'
  FROM pak_floods_2022 WHERE trim(district) <> ''
),
ovr AS (
  SELECT province, lower(regexp_replace(district_raw, '[^A-Za-z]', '')) AS raw_key,
         max(district_std) AS district_std              -- NULL only if every row says drop
  FROM district_name_override
  GROUP BY 1, 2
),
cen AS (
  SELECT province, name_key, min(district) AS district
  FROM stg_districts
  GROUP BY 1, 2
)
SELECT
  r.source, r.province, r.district_raw,
  IF(o.raw_key IS NOT NULL, o.district_std, c.district)  AS district_std,
  CASE WHEN o.raw_key IS NOT NULL AND o.district_std IS NULL THEN 'dropped'
       WHEN o.raw_key IS NOT NULL THEN 'manual'
       WHEN c.district IS NOT NULL THEN 'auto'
       ELSE 'unmatched' END                              AS match_method
FROM raw_names r
LEFT JOIN ovr o
  ON o.province = r.province AND o.raw_key = lower(regexp_replace(r.district_raw, '[^A-Za-z]', ''))
LEFT JOIN cen c
  ON c.province = r.province AND c.name_key = lower(regexp_replace(r.district_raw, '[^A-Za-z]', ''));

-- Review after every load; add rows to the override seed (in both SQL folders) until empty.
CREATE OR REPLACE VIEW district_name_unmatched AS
SELECT m.*,
       IF(m.match_method = 'unmatched', 'no census match', 'override target not in stg_districts') AS issue
FROM district_name_map m
WHERE m.province IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
  AND (m.match_method = 'unmatched'
       OR (m.match_method = 'manual'
           AND NOT EXISTS (SELECT 1 FROM stg_districts d
                           WHERE d.province = m.province AND d.district = m.district_std)));

-- ---------------------------------------------------------------------------
-- Clean district-week-disease table (long). Missing row = not reported that week.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg_idsr_cases AS
SELECT
  t.year,
  t.iso_week,
  t.province,
  m.district_std                                          AS district,
  a.disease,
  sum(t.cases)                                            AS cases,
  max(t.source_pdf)                                       AS source_pdf
FROM stg_idsr_typed t
JOIN district_name_map m
  ON m.source = 'idsr' AND m.province = t.province AND m.district_raw = t.district_raw
JOIN disease_alias_key a                                  -- inner join drops out-of-scope diseases
  ON a.disease_key = t.disease_key
WHERE m.district_std IS NOT NULL
  AND t.cases >= 0
  AND t.iso_week BETWEEN 1 AND 53
  AND t.province IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
GROUP BY 1, 2, 3, 4, 5;

-- Which districts reported in each week (any disease with a number, in scope or not).
CREATE OR REPLACE VIEW stg_idsr_reporting AS
SELECT DISTINCT t.year, t.iso_week, t.province, m.district_std AS district
FROM stg_idsr_typed t
JOIN district_name_map m
  ON m.source = 'idsr' AND m.province = t.province AND m.district_raw = t.district_raw
WHERE m.district_std IS NOT NULL
  AND t.cases IS NOT NULL
  AND t.iso_week BETWEEN 1 AND 53
  AND t.province IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan');

-- ---------------------------------------------------------------------------
-- Weather: daily city data -> ISO week
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg_weather_weekly AS
WITH d AS (
  SELECT
    try_cast("date" AS date)                              AS d,
    trim(city)                                            AS city,
    CASE upper(trim(province))
      WHEN 'KP' THEN 'Khyber Pakhtunkhwa' WHEN 'KPK' THEN 'Khyber Pakhtunkhwa'
      WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
      WHEN 'SINDH' THEN 'Sindh' WHEN 'BALOCHISTAN' THEN 'Balochistan'
      ELSE trim(province) END                             AS province,
    try_cast(precip_mm AS double)                         AS precip_mm,
    try_cast(rain_mm AS double)                           AS rain_mm,
    try_cast(temp_mean_c AS double)                       AS temp_mean_c,
    try_cast(rel_humidity_mean_pct AS double)             AS rel_humidity_mean_pct
  FROM pak_weather
)
SELECT
  city, province,
  year_of_week(d)                                         AS year,
  week_of_year(d)                                         AS iso_week,
  sum(precip_mm)                                          AS precip_mm_sum,
  sum(rain_mm)                                            AS rain_mm_sum,
  max(precip_mm)                                          AS precip_mm_max_day,
  avg(temp_mean_c)                                        AS temp_mean_c,
  avg(rel_humidity_mean_pct)                              AS rel_humidity_mean_pct,
  count(*)                                                AS n_days
FROM d
WHERE d IS NOT NULL
  AND province IN ('Sindh', 'Khyber Pakhtunkhwa', 'Balochistan')
GROUP BY 1, 2, 3, 4;

-- ---------------------------------------------------------------------------
-- 2022 flood exposure, names standardised. A newer district mapped to its parent
-- (Lehri -> Sibi) gives two rows for one district: keep the parent's own row.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW stg_floods_2022 AS
SELECT district, province, flood_extent_aug_km2, pop_exposed_aug, pop_exposed_share_aug
FROM (
  SELECT
    m.district_std                                        AS district,
    m.province,
    try_cast(f.flood_extent_aug01_31_km2 AS double)       AS flood_extent_aug_km2,
    try_cast(f.pop_exposed_aug01_31 AS bigint)            AS pop_exposed_aug,
    try_cast(f.pop_exposed_share_aug01_31 AS double)      AS pop_exposed_share_aug,
    row_number() OVER (
      PARTITION BY m.province, m.district_std
      ORDER BY IF(lower(regexp_replace(f.district, '[^A-Za-z]', ''))
                  = lower(regexp_replace(m.district_std, '[^A-Za-z]', '')), 0, 1),
               f.district)                                AS rn
  FROM pak_floods_2022 f
  JOIN district_name_map m
    ON m.source = 'floods_2022'
   AND m.province = CASE upper(trim(f.province))
                      WHEN 'KP' THEN 'Khyber Pakhtunkhwa' WHEN 'KPK' THEN 'Khyber Pakhtunkhwa'
                      WHEN 'KHYBER PAKHTUNKHWA' THEN 'Khyber Pakhtunkhwa'
                      WHEN 'SINDH' THEN 'Sindh' WHEN 'BALOCHISTAN' THEN 'Balochistan'
                      ELSE trim(f.province) END
   AND m.district_raw = trim(f.district)
  WHERE m.district_std IS NOT NULL
) x
WHERE rn = 1;
