# EDA: did the 2025 floods move disease counts?

Data: NIH Pakistan IDSR weekly bulletins, ISO weeks 22-48 of 2024 (baseline) and 2025 (flood year).
53 bulletins parsed, 105 districts in Sindh, KP and Balochistan. Rainfall from `pakdata` (ERA5).
Charts are made by `eda/make_charts.py` (`make charts`) and saved in `eda/charts/`. Inputs are summary tables in `eda/data/`.

## The data

| Item | Value |
|---|---|
| Bulletins | 53 of 54 (2025 week 46 is a broken link on the NIH site) |
| Rows | 5,046 district-weeks, 6 diseases |
| Districts | 105 (Sindh 30, KP about 38, Balochistan 18 to 35 a week) |
| Always present | malaria, acute diarrhoea, bloody diarrhoea, typhoid (above 99.7% of district-weeks) |
| Mostly missing | cholera/AWD (26%), dengue (11%) |
| Not covered | Punjab, which does not report into NIH IDSR |

Why cholera and dengue are mostly missing: each bulletin only lists a province's top 10 diseases that week.
A missing value means "not in the top 10", not zero. Treat these two as partial.

## Quality checks

- 2024 week 47 parsed only partly in the EDA run (17 districts), so it is left out of the charts. The final scraper rebuilds that table from word positions and gets the full week.
- Balochistan's reporting swings between 18 and 35 districts a week (see chart). So we compare **cases per reporting district**, never raw totals.

![Reporting completeness](../eda/charts/05_reporting_completeness.png)


- About 20 raw district names were garbled by the PDF fonts ("Quetat") or split across lines ("Shaheed" / "Benazirabad"). They are fixed in the scraper (`NAME_FIX`) and mapped to census names in `data/reference/district_map.csv` and `district_name_override` (`athena/01_staging.sql`), which also links each district to its census 2023 name. Hub and Usta Muhammad are new districts with no separate census row.
- Karachi South jumps from 86 to 3,538 acute diarrhoea cases a week. This looks like a reporting change, not an outbreak. Flag it in the dashboard.
- All counts are **suspected** cases, not lab confirmed.

## Findings

Windows: province ratios use the peak flood weeks (ISO 33-40) against the pre-flood weeks (22-27). District tables use the wider monsoon window (28-40), which is also what the Athena KPI views use.

**1. Rain: 2025 was wetter in the north and drier in the south** (late June to mid Sept).

![Rainfall by city](../eda/charts/04_rainfall_by_city.png)

Lahore had 1.7x the 2024 rain, Islamabad 1.5x, Peshawar 1.3x. Sukkur had 0.4x and Quetta 0.4x.
Sindh's 2025 flooding came down the Indus and Chenab, not from local rain.

**2. KP shows the clearest flood signal.**

![Weekly cases per reporting district](../eda/charts/01_weekly_by_province.png)


| KP, cases per district per week, 2025 vs 2024 | Before floods (wk 22-27) | Flood weeks (wk 33-40) | After (wk 41-48) |
|---|---|---|---|
| Malaria | 0.91x | 1.26x | 1.02x |
| Acute diarrhoea | 1.26x | 1.46x | 1.53x |
| Typhoid | 1.22x | 1.19x | 1.07x |

Diarrhoea was already 26% higher before the floods, so a plain year-on-year comparison overstates the flood effect.
Measured against the pre-flood gap, malaria was about 39% above expected in the flood weeks and diarrhoea about 16% above.

**3. Sindh: malaria rose late, along the river.** Province-wide the flood weeks look normal (malaria 0.92x),
but weeks 41-48 are 1.23x. That lag fits malaria, which follows standing water by a few weeks.
At district level the rises sit on the Indus flood path:

| District | Malaria cases a week, wk 28-40, 2024 | 2025 | Change |
|---|---|---|---|
| Hyderabad | 463 | 1,242 | +168% |
| Ghotki | 2,303 | 4,462 | +94% |
| Matiari | 2,212 | 3,844 | +74% |
| Sanghar | 3,906 | 5,702 | +46% |
| Jamshoro | 2,162 | 3,063 | +42% |

Ghotki is one of the three districts with the most people displaced in Sindh.

**4. KP districts lead the diarrhoea rises.**

![Diarrhoea change by district](../eda/charts/02_district_change_diarrhoea.png)

![Malaria change by district](../eda/charts/03_district_change_malaria.png)

 Charsadda +205% (also the centre of KP's 2025 dengue outbreak),
Kohat +158%, Karak +124%, Khyber +97%, Dir Upper +91%, Mardan +83%, Nowshera +55%.
86% of KP districts had more acute diarrhoea in 2025, against 27% in Sindh.

**5. The worst-hit district looks flat.** Buner, where the most people died in KP, shows no rise
(diarrhoea 385 to 395 a week, malaria 315 to 261). Possible reasons: health facilities damaged, people displaced, or
patients treated in relief camps outside IDSR. This is a gap worth stating in the report, not a sign that nothing happened.

**6. Balochistan is mostly down**, in line with its low 2025 rain. Its numbers are noisy because reporting varies.

## What this means for the KPIs

- Use **rate per reporting district per week**, or per 100k people using census 2023 population.
- Show 2025 against 2024 **and** against the pre-flood weeks (wk 22-27), so the before-and-after gap is fair.
- Track a **lag**: malaria peaks 2 to 6 weeks after the flood peak.
- Hotspot rule for the dashboard: a district is a hotspot when its flood-weeks rate is at least 1.5x its 2024 rate and it had a real base (at least 200 cases a week).
- Show reporting completeness next to every chart.

## Limits

- Two years only. One normal year is a thin baseline.
- IDSR counts depend on how many sites report and on care-seeking, both of which change in a disaster.
- No Punjab data, though Punjab had the second highest flood deaths.
- The 2022 UNOSAT flood map in `pakdata` is for 2022, not 2025. Use it only as a "flood-prone district" flag.
