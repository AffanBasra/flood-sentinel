-- 03_kpi_views.sql: Athena (Trino) version of snowflake/06_kpi_views.sql. Same five KPI
-- views with the same columns (lower case), so bi/export_kpis_to_sheets.py and the Looker
-- report work from either source. Formulas and caveats: docs/kpis.md.
-- Translation notes: QUALIFY -> row_number() in a subquery; IFF -> IF; integer counts are
-- cast to double before dividing (Trino's 7 / 2 is 3).

-- Base: one row per district x week x disease with all labels (study window of the
-- baseline and study years only).
CREATE OR REPLACE VIEW v_cases_enriched AS
SELECT
  w.week_id, w.year, w.period, w.iso_week, w.iso_year_week, w.week_start_date,
  w.is_pre_flood_window, w.is_flood_window, w.data_note,
  d.district_id, d.district, d.province, d.in_census, d.population_2023,
  x.disease, x.disease_label, x.transmission, x.fully_reported,
  f.cases, f.cases_per_100k
FROM fact_disease_weekly f
JOIN dim_week w     ON w.week_id = f.week_id
JOIN dim_district d ON d.district_id = f.district_id
JOIN dim_disease x  ON x.disease_id = f.disease_id
WHERE w.is_study_window AND w.period IS NOT NULL;

-- ---------------------------------------------------------------------------
-- kpi_weekly_province: weekly cases by province, disease and year, with
-- per-reporting-district and per-100k-reporting-population rates.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW kpi_weekly_province AS
WITH rep AS (
  SELECT r.week_id, d.province,
         count(*)               AS districts_reporting,
         sum(d.population_2023) AS reporting_population    -- NULL populations are skipped
  FROM fact_district_reporting r
  JOIN dim_district d ON d.district_id = r.district_id
  GROUP BY 1, 2
),
c AS (
  SELECT week_id, year, period, iso_week, iso_year_week, week_start_date, data_note,
         province, disease, disease_label, fully_reported,
         sum(cases)                                       AS cases,
         sum(IF(population_2023 IS NOT NULL, cases, 0))   AS cases_in_census_districts
  FROM v_cases_enriched
  GROUP BY 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11
)
SELECT
  c.province,
  c.year,
  c.period,
  c.iso_week,
  c.disease,
  c.cases,
  rep.districts_reporting,
  round(c.cases / CAST(nullif(rep.districts_reporting, 0) AS double), 2) AS cases_per_reporting_district,
  round(c.cases_in_census_districts * 100000 / CAST(nullif(rep.reporting_population, 0) AS double), 3) AS cases_per_100k_reporting_pop,
  c.week_id, c.iso_year_week, c.week_start_date, c.data_note,
  c.disease_label, c.fully_reported
FROM c
LEFT JOIN rep ON rep.week_id = c.week_id AND rep.province = c.province;

-- ---------------------------------------------------------------------------
-- kpi_district_change: average weekly cases per district and disease in the flood
-- window and the pre-flood window, baseline year and study year.
-- Average = cases / weeks the district reported in that window and year; a missing
-- disease row in a reported week counts as 0.
-- baseline_adjusted_ratio = (flood study / flood baseline) / (pre study / pre baseline).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW kpi_district_change AS
WITH rep AS (
  SELECT r.district_id, w.period, IF(w.is_flood_window, 'FLOOD', 'PRE') AS win,
         count(*) AS weeks_reported
  FROM fact_district_reporting r
  JOIN dim_week w ON w.week_id = r.week_id
  WHERE (w.is_flood_window OR w.is_pre_flood_window) AND w.period IS NOT NULL
  GROUP BY 1, 2, 3
),
cs AS (
  SELECT district_id, disease, period, IF(is_flood_window, 'FLOOD', 'PRE') AS win,
         sum(cases) AS cases
  FROM v_cases_enriched
  WHERE is_flood_window OR is_pre_flood_window
  GROUP BY 1, 2, 3, 4
),
base AS (
  SELECT rep.district_id, x.disease, rep.period, rep.win, rep.weeks_reported,
         CAST(coalesce(cs.cases, 0) AS double) / rep.weeks_reported AS avg_weekly
  FROM rep
  CROSS JOIN dim_disease x
  LEFT JOIN cs ON cs.district_id = rep.district_id AND cs.disease = x.disease
              AND cs.period = rep.period AND cs.win = rep.win
),
wide AS (
  SELECT district_id, disease,
         max(IF(win = 'PRE'   AND period = 'baseline', weeks_reported)) AS weeks_reported_pre_baseline,
         max(IF(win = 'PRE'   AND period = 'study',    weeks_reported)) AS weeks_reported_pre_study,
         max(IF(win = 'FLOOD' AND period = 'baseline', weeks_reported)) AS weeks_reported_flood_baseline,
         max(IF(win = 'FLOOD' AND period = 'study',    weeks_reported)) AS weeks_reported_flood_study,
         max(IF(win = 'PRE'   AND period = 'baseline', avg_weekly))     AS pb,
         max(IF(win = 'PRE'   AND period = 'study',    avg_weekly))     AS ps,
         max(IF(win = 'FLOOD' AND period = 'baseline', avg_weekly))     AS fb,
         max(IF(win = 'FLOOD' AND period = 'study',    avg_weekly))     AS fs
  FROM base
  GROUP BY 1, 2
)
SELECT
  d.district,
  d.province,
  w.disease,
  round(w.fb, 2)                                                       AS avg_weekly_flood_baseline,
  round(w.fs, 2)                                                       AS avg_weekly_flood_study,
  round(w.fs - w.fb, 2)                                                AS abs_change_flood,
  round((w.fs - w.fb) / nullif(w.fb, 0) * 100, 1)                      AS pct_change_flood,
  round(w.fs / nullif(w.fb, 0), 3)                                     AS ratio_flood_study_baseline,
  round(w.pb, 2)                                                       AS avg_weekly_pre_baseline,
  round(w.ps, 2)                                                       AS avg_weekly_pre_study,
  round(w.ps / nullif(w.pb, 0), 3)                                     AS ratio_pre_study_baseline,
  round((w.fs / nullif(w.fb, 0)) / nullif(w.ps / nullif(w.pb, 0), 0), 3) AS baseline_adjusted_ratio,
  round(w.fb / nullif(d.population_2023, 0) * 100000, 3)               AS avg_weekly_per_100k_flood_baseline,
  round(w.fs / nullif(d.population_2023, 0) * 100000, 3)               AS avg_weekly_per_100k_flood_study,
  w.weeks_reported_pre_baseline, w.weeks_reported_pre_study,
  w.weeks_reported_flood_baseline, w.weeks_reported_flood_study,
  c.baseline_year, c.study_year,
  x.disease_label, x.fully_reported,
  d.district_id, d.in_census, d.population_2023, d.flood2022_pop_exposed_share
FROM wide w
CROSS JOIN study_config c
JOIN dim_district d ON d.district_id = w.district_id
JOIN dim_disease x  ON x.disease = w.disease;

-- ---------------------------------------------------------------------------
-- kpi_hotspots: study-year flood-window average >= 1.5x the baseline average, with a
-- real base (baseline average >= dim_disease.hotspot_min_avg_baseline) and at least
-- 7 flood-window weeks reported in each year.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW kpi_hotspots AS
SELECT
  k.district, k.province, k.disease,
  k.avg_weekly_flood_baseline, k.avg_weekly_flood_study, k.pct_change_flood, k.ratio_flood_study_baseline,
  k.avg_weekly_pre_baseline, k.avg_weekly_pre_study, k.baseline_adjusted_ratio,
  k.baseline_adjusted_ratio > 1                   AS above_pre_flood_trend,
  k.avg_weekly_per_100k_flood_baseline, k.avg_weekly_per_100k_flood_study,
  k.weeks_reported_flood_baseline, k.weeks_reported_flood_study,
  x.hotspot_min_avg_baseline                      AS min_avg_baseline_threshold,
  1.5                                             AS min_ratio_threshold,
  7                                               AS min_weeks_reported,
  k.baseline_year, k.study_year,
  k.disease_label, k.district_id, k.population_2023
FROM kpi_district_change k
JOIN dim_disease x ON x.disease = k.disease
WHERE x.hotspot_min_avg_baseline IS NOT NULL
  AND k.weeks_reported_flood_baseline >= 7
  AND k.weeks_reported_flood_study >= 7
  AND k.avg_weekly_flood_baseline >= x.hotspot_min_avg_baseline
  AND k.avg_weekly_flood_study >= 1.5 * k.avg_weekly_flood_baseline;

-- ---------------------------------------------------------------------------
-- kpi_peak_week: peak week per province / district, disease and year (study window).
-- District rows peak on cases; province rows peak on cases_per_reporting_district.
-- Ties go to the earlier week. rain_peak_iso_week is the wettest week for the same area
-- and year; flood_ref_week comes from study_config.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW kpi_peak_week AS
WITH rain_d AS (
  SELECT district_id, year, rain_peak_iso_week, rain_peak_mm
  FROM (
    SELECT f.district_id, w.year, w.iso_week AS rain_peak_iso_week, f.rain_mm_sum AS rain_peak_mm,
           row_number() OVER (PARTITION BY f.district_id, w.year
                              ORDER BY f.rain_mm_sum DESC, w.iso_week) AS rn
    FROM fact_weather_weekly f
    JOIN dim_week w ON w.week_id = f.week_id
    WHERE w.is_study_window AND w.period IS NOT NULL AND f.rain_mm_sum IS NOT NULL
  ) t
  WHERE rn = 1
),
rain_p AS (
  SELECT province, year, rain_peak_iso_week, rain_peak_mm
  FROM (
    SELECT province, year, iso_week AS rain_peak_iso_week, rain_mm AS rain_peak_mm,
           row_number() OVER (PARTITION BY province, year
                              ORDER BY rain_mm DESC NULLS LAST, iso_week) AS rn
    FROM (
      SELECT d.province, w.year, w.iso_week, avg(f.rain_mm_sum) AS rain_mm
      FROM fact_weather_weekly f
      JOIN dim_week w     ON w.week_id = f.week_id
      JOIN dim_district d ON d.district_id = f.district_id
      WHERE w.is_study_window AND w.period IS NOT NULL
      GROUP BY 1, 2, 3
    ) a
  ) t
  WHERE rn = 1
),
peak_d AS (
  SELECT * FROM (
    SELECT 'district' AS geo_level, province, district, district_id, disease, year,
           iso_week AS peak_iso_week, week_start_date AS peak_week_start,
           'CASES' AS peak_metric, CAST(cases AS double) AS peak_value,
           cases_per_100k AS peak_cases_per_100k,
           row_number() OVER (PARTITION BY district_id, disease, year
                              ORDER BY cases DESC, iso_week) AS rn
    FROM v_cases_enriched
  ) t
  WHERE rn = 1
),
peak_p AS (
  SELECT * FROM (
    SELECT 'province' AS geo_level, province, CAST(NULL AS varchar) AS district,
           CAST(NULL AS bigint) AS district_id, disease, year,
           iso_week AS peak_iso_week, week_start_date AS peak_week_start,
           'CASES_PER_REPORTING_DISTRICT' AS peak_metric, cases_per_reporting_district AS peak_value,
           cases_per_100k_reporting_pop AS peak_cases_per_100k,
           row_number() OVER (PARTITION BY province, disease, year
                              ORDER BY cases_per_reporting_district DESC NULLS LAST, iso_week) AS rn
    FROM kpi_weekly_province
  ) t
  WHERE rn = 1
)
SELECT
  p.geo_level, p.province, p.district, p.disease, p.year,
  p.peak_iso_week, p.peak_week_start, p.peak_metric, p.peak_value, p.peak_cases_per_100k,
  rd.rain_peak_iso_week, rd.rain_peak_mm,
  p.peak_iso_week - rd.rain_peak_iso_week   AS weeks_after_rain_peak,
  c.flood_ref_week                          AS flood_ref_week,
  p.peak_iso_week - c.flood_ref_week        AS weeks_after_flood_ref,
  p.district_id
FROM peak_d p
CROSS JOIN study_config c
LEFT JOIN rain_d rd ON rd.district_id = p.district_id AND rd.year = p.year
UNION ALL
SELECT
  p.geo_level, p.province, p.district, p.disease, p.year,
  p.peak_iso_week, p.peak_week_start, p.peak_metric, p.peak_value, p.peak_cases_per_100k,
  rp.rain_peak_iso_week, rp.rain_peak_mm,
  p.peak_iso_week - rp.rain_peak_iso_week,
  c.flood_ref_week,
  p.peak_iso_week - c.flood_ref_week,
  p.district_id
FROM peak_p p
CROSS JOIN study_config c
LEFT JOIN rain_p rp ON rp.province = p.province AND rp.year = p.year;

-- ---------------------------------------------------------------------------
-- kpi_reporting_completeness: districts reporting per province and week
-- (a week with no bulletin shows 0%).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW kpi_reporting_completeness AS
WITH total AS (
  SELECT province, count(*) AS districts_total FROM dim_district GROUP BY 1
),
rep AS (
  SELECT r.week_id, d.province, count(*) AS districts_reporting
  FROM fact_district_reporting r
  JOIN dim_district d ON d.district_id = r.district_id
  GROUP BY 1, 2
)
SELECT
  t.province, w.year, w.period, w.iso_week,
  coalesce(rep.districts_reporting, 0)                                  AS districts_reporting,
  t.districts_total,
  round(CAST(coalesce(rep.districts_reporting, 0) AS double) / t.districts_total * 100, 1) AS completeness_pct,
  w.week_id, w.iso_year_week, w.week_start_date, w.data_note
FROM dim_week w
CROSS JOIN total t
LEFT JOIN rep ON rep.week_id = w.week_id AND rep.province = t.province
WHERE w.is_study_window AND w.period IS NOT NULL;

-- ---------------------------------------------------------------------------
-- Supporting view for the "Rain vs cases" page: district-week cases with same-week and
-- 2-week-lagged rainfall (vector-borne disease usually lags rain).
-- ---------------------------------------------------------------------------
CREATE OR REPLACE VIEW v_rain_vs_cases AS
WITH wx AS (
  SELECT f.*, w.year, w.iso_week,
         lag(f.rain_mm_sum, 2) OVER (PARTITION BY f.district_id, w.year ORDER BY w.iso_week) AS rain_mm_sum_lag2
  FROM fact_weather_weekly f
  JOIN dim_week w ON w.week_id = f.week_id
),
cs AS (
  SELECT week_id, district_id, district, province,
         sum(IF(transmission = 'waterborne', cases, 0))   AS waterborne_cases,
         sum(IF(transmission = 'vector-borne', cases, 0)) AS vector_borne_cases,
         sum(cases_per_100k)                              AS all_cases_per_100k
  FROM v_cases_enriched
  GROUP BY 1, 2, 3, 4
)
SELECT cs.*, wx.year, wx.iso_week, wx.weather_city,
       wx.rain_mm_sum, wx.rain_mm_sum_lag2, wx.temp_mean_c, wx.rel_humidity_mean_pct
FROM cs
JOIN wx ON wx.week_id = cs.week_id AND wx.district_id = cs.district_id;
