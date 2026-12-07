# Data sources, caveats and licences

## Data sources

| Source | What we use | Link |
|---|---|---|
| NIH Pakistan IDSR weekly bulletin | Suspected cases by district, week, disease | https://www.nih.org.pk/phb/weekly-bulletin |
| pakdata (Python package) | `pak_census_districts`, `pak_weather`, `pak_floods_2022`, `pak_economy` | https://github.com/junaidaslam2006/pakData |
| World Bank WDI (via pakdata `pak_economy`) | National context indicators | https://databank.worldbank.org/source/world-development-indicators |

Diseases: `malaria`, `acute_diarrhoea` (AD non-cholera), `bloody_diarrhoea`, `typhoid`, `cholera_awd`, `dengue`.

## Data caveats

- IDSR counts are **suspected** cases, not lab-confirmed.
- **Punjab does not report** to NIH IDSR, so it is out of scope.
- **2025 week 46 is missing** (broken link on the NIH site). 2024 week 47 has an unusual table layout; the current scraper rebuilds it from word positions, but the EDA charts leave it out. Both are flagged in `DIM_WEEK.DATA_NOTE`.
- **Dengue and cholera/AWD are only partly reported**: each province table lists only that week's top 10 diseases, so a missing row means "not in top 10", not zero.
- **Reporting completeness varies**: Balochistan reports 18 to 35 districts per week. Compare **per-reporting-district rates**, not raw totals.
- Weather is **city level** (16 cities in pakdata). Each district is linked to its own or nearest city, so rainfall is approximate for rural districts.
- Census population is 2023; it is used as the denominator for every year.

## Licence

Code: [MIT](../LICENSE). Data keeps its source licence: pakdata weather (Open-Meteo / ERA5) and `pak_economy` (World Bank WDI) are CC BY 4.0; the census is PBS open data (attribution); `pak_floods_2022` (UNOSAT via HDX) is **CC BY-SA 4.0**, so any shared copy or derivative of that file must keep the same licence. Credit NIH Pakistan for IDSR data. Raw data files are not committed to this repo.
