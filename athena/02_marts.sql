-- 02_marts.sql: Athena (Trino) version of snowflake/05_marts.sql. Same star schema, as
-- views rather than rebuilt tables: the data is a few MB, so computing on read costs
-- fractions of a cent and is never stale. Grain of fact_disease_weekly: one row per
-- district x ISO week x disease that IDSR reported.
-- Trino divides integers as integers, so every rate below divides a double.

CREATE OR REPLACE VIEW dim_district AS
SELECT
  d.district_id, d.district, d.province, d.division,
  d.in_census, d.census_parent_district, d.population_2023,
  d.weather_city, d.weather_city_is_default,
  f.pop_exposed_share_aug AS flood2022_pop_exposed_share
FROM stg_districts d
LEFT JOIN stg_floods_2022 f ON f.district = d.district AND f.province = d.province;

-- Full calendar 2000-2099 so missing weeks still appear on charts. Study flags and
-- period come from study_config; notes from week_data_note.
CREATE OR REPLACE VIEW dim_week AS
WITH g AS (
  SELECT
    y AS year,
    w AS iso_week,
    date_add('day', (w - 1) * 7 + 1 - day_of_week(from_iso8601_date(CAST(y AS varchar) || '-01-04')),
             from_iso8601_date(CAST(y AS varchar) || '-01-04'))         AS week_start_date
  FROM UNNEST(sequence(2000, 2099)) AS ys (y)
  CROSS JOIN UNNEST(sequence(1, 53)) AS ws (w)
)
SELECT
  g.year * 100 + g.iso_week                                            AS week_id,
  g.year,
  g.iso_week,
  CAST(g.year AS varchar) || '-W' || lpad(CAST(g.iso_week AS varchar), 2, '0') AS iso_year_week,
  g.week_start_date,
  date_add('day', 6, g.week_start_date)                                AS week_end_date,
  g.year = c.study_year                                                AS is_study_year,
  g.year = c.baseline_year                                             AS is_baseline_year,
  CASE WHEN g.year = c.study_year    THEN 'study'
       WHEN g.year = c.baseline_year THEN 'baseline' END               AS period,
  g.iso_week BETWEEN c.study_week_from AND c.study_week_to             AS is_study_window,
  g.iso_week BETWEEN c.pre_week_from   AND c.pre_week_to               AS is_pre_flood_window,
  g.iso_week BETWEEN c.flood_week_from AND c.flood_week_to             AS is_flood_window,
  n.note                                                               AS data_note
FROM g
CROSS JOIN study_config c
LEFT JOIN week_data_note n ON n.year = g.year AND n.iso_week = g.iso_week
WHERE year_of_week(g.week_start_date) = g.year;   -- drops week 53 in 52-week years

-- Same rows as Snowflake ANALYTICS.DIM_DISEASE (a test keeps them equal).
CREATE OR REPLACE VIEW dim_disease AS
SELECT * FROM (VALUES
  (1, 'malaria',          'Malaria',                       'vector-borne', TRUE,  200),
  (2, 'acute_diarrhoea',  'Acute diarrhoea (non-cholera)', 'waterborne',   TRUE,  300),
  (3, 'bloody_diarrhoea', 'Bloody diarrhoea',              'waterborne',   TRUE,  100),
  (4, 'typhoid',          'Typhoid',                       'waterborne',   TRUE,  35),
  (5, 'cholera_awd',      'Cholera / AWD',                 'waterborne',   FALSE, NULL),
  (6, 'dengue',           'Dengue',                        'vector-borne', FALSE, NULL)
) AS t (disease_id, disease, disease_label, transmission, fully_reported, hotspot_min_avg_baseline);

CREATE OR REPLACE VIEW fact_disease_weekly AS
SELECT
  c.year * 100 + c.iso_week                                            AS week_id,
  d.district_id,
  x.disease_id,
  c.cases,
  round(c.cases * 100000 / CAST(nullif(d.population_2023, 0) AS double), 4) AS cases_per_100k,
  c.source_pdf
FROM stg_idsr_cases c
JOIN dim_district d ON d.district = c.district AND d.province = c.province
JOIN dim_disease x ON x.disease = c.disease;

-- One row per district x week it reported.
CREATE OR REPLACE VIEW fact_district_reporting AS
SELECT r.year * 100 + r.iso_week AS week_id, d.district_id
FROM stg_idsr_reporting r
JOIN dim_district d ON d.district = r.district AND d.province = r.province;

-- District grain via the mapped weather city.
CREATE OR REPLACE VIEW fact_weather_weekly AS
SELECT
  w.year * 100 + w.iso_week AS week_id,
  d.district_id,
  w.city AS weather_city,
  w.precip_mm_sum, w.rain_mm_sum, w.precip_mm_max_day,
  w.temp_mean_c, w.rel_humidity_mean_pct, w.n_days
FROM stg_weather_weekly w
JOIN dim_district d ON d.weather_city = w.city;

-- Static covariates, one row per district (census columns NULL for extra districts).
CREATE OR REPLACE VIEW fact_district_profile AS
SELECT
  d.district_id, p.population_2023, p.population_2017, p.area_sq_km,
  round(p.population_2023 / CAST(nullif(p.area_sq_km, 0) AS double), 2) AS pop_density_per_sq_km,
  p.urban_pct, p.literacy_rate_pct,
  p.hh_drinking_water_inside_pct, p.hh_no_toilet_pct,
  d.flood2022_pop_exposed_share
FROM dim_district d
LEFT JOIN stg_districts p ON p.district_id = d.district_id;
