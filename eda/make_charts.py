"""EDA charts for flood-sentinel: 2025 (flood year) vs 2024 (baseline), weeks 22-48."""
import pandas as pd, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from pathlib import Path

C24, C25, INK, INK2, GRID = "#257de0", "#f47230", "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 10, "axes.edgecolor": INK2, "axes.labelcolor": INK2,
    "xtick.color": INK2, "ytick.color": INK2, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.titleweight": "bold",
    "axes.titlesize": 11, "axes.titlecolor": INK})
OUT = Path("eda/charts"); OUT.mkdir(parents=True, exist_ok=True)
p = pd.read_csv("eda/data/province_weekly.csv")
p = p[~((p.year == 2024) & (p.week == 47))]          # 2024 wk 47 only partly parsed
d = pd.read_csv("eda/data/district_w28_40_avg.csv")
DIS = [("malaria", "Malaria"), ("acute_diarrhoea", "Acute diarrhoea"), ("typhoid", "Typhoid")]
PROV = ["Sindh", "KP", "Balochistan"]

# 1. weekly cases per reporting district, small multiples
fig, axes = plt.subplots(3, 3, figsize=(12, 9), sharex=True)
for i, (col, name) in enumerate(DIS):
    for j, prov in enumerate(PROV):
        ax = axes[i, j]
        for yr, c in ((2024, C24), (2025, C25)):
            s = p[(p.province == prov) & (p.year == yr)].sort_values("week")
            y = s[col] / s.n_districts
            ax.plot(s.week, y, color=c, lw=2)
            ax.annotate(str(yr), (s.week.iloc[-1], y.iloc[-1]), xytext=(4, 0), textcoords="offset points",
                        color=INK, fontsize=8, va="center")
        ax.axvspan(33, 38, color="#efefef", zorder=0)
        if i == 0: ax.set_title(prov)
        if j == 0: ax.set_ylabel(f"{name}\ncases per district / week")
        if i == 2: ax.set_xlabel("ISO week")
        ax.set_xlim(22, 50)
fig.suptitle("Weekly suspected cases per reporting district, 2025 (flood year) vs 2024\n"
             "Shaded: weeks 33-38, peak flooding (mid Aug to late Sep 2025)", x=0.02, ha="left", color=INK)
fig.text(0.02, 0.005, "Source: NIH Pakistan IDSR weekly bulletins. Punjab not reported. Divided by districts reporting that week.",
         color=INK2, fontsize=8)
fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(OUT / "01_weekly_by_province.png", dpi=150); plt.close(fig)

# 2. district change, weeks 28-40 weekly average
def change_chart(col24, col25, label, fname, min_base):
    x = d[d[col24] >= min_base].copy()
    x["pct"] = (x[col25] / x[col24] - 1) * 100
    x = pd.concat([x.nlargest(12, "pct"), x.nsmallest(6, "pct")]).drop_duplicates("district").sort_values("pct")
    fig, ax = plt.subplots(figsize=(8, 7))
    cols = [C25 if v > 0 else C24 for v in x.pct]
    ax.barh([f"{r.district} ({r.province})" for r in x.itertuples()], x.pct, color=cols, height=0.7)
    for k, v in enumerate(x.pct):
        ax.text(v + (3 if v >= 0 else -3), k, f"{v:+.0f}%", va="center", ha="left" if v >= 0 else "right", fontsize=8, color=INK)
    ax.axvline(0, color=INK2, lw=1); ax.grid(axis="y", visible=False); ax.set_xlim(min(x.pct.min() - 30, -40), x.pct.max() + 30)
    ax.set_xlabel("Change in average weekly cases, weeks 28-40, 2025 vs 2024")
    ax.set_title(f"{label}: biggest district rises and falls\n(districts with at least {min_base} cases/week in 2024)", loc="left")
    fig.text(0.01, 0.005, "Source: NIH IDSR. Orange = rise, blue = fall.", color=INK2, fontsize=8)
    fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(OUT / fname, dpi=150); plt.close(fig)
change_chart("ad_2024", "ad_2025", "Acute diarrhoea", "02_district_change_diarrhoea.png", 300)
change_chart("mal_2024", "mal_2025", "Malaria", "03_district_change_malaria.png", 200)

# 3. rainfall from pakdata
w = pd.read_csv("eda/data/weather_weekly_2024_2025.csv")
r = w[w.week.between(26, 38)].groupby(["city", "iso_year"]).rain_mm.sum().unstack()
r = r.sort_values(2025)
fig, ax = plt.subplots(figsize=(8, 6.5))
yy = range(len(r))
ax.barh([v + 0.2 for v in yy], r[2024], height=0.38, color=C24, label="2024")
ax.barh([v - 0.2 for v in yy], r[2025], height=0.38, color=C25, label="2025")
ax.set_yticks(list(yy)); ax.set_yticklabels(r.index); ax.grid(axis="y", visible=False)
ax.legend(frameon=False, loc="lower right"); ax.set_xlabel("Total rainfall, mm (ISO weeks 26-38, late Jun to mid Sep)")
ax.set_title("Monsoon rain by city: 2025 was wetter in the north, drier in Sindh and Balochistan", loc="left")
fig.text(0.01, 0.005, "Source: pakdata pak_weather (ERA5 reanalysis via Open-Meteo).", color=INK2, fontsize=8)
fig.tight_layout(rect=(0, 0.02, 1, 1)); fig.savefig(OUT / "04_rainfall_by_city.png", dpi=150); plt.close(fig)

# 4. reporting completeness
fig, ax = plt.subplots(figsize=(9, 3.6))
for prov, ls in zip(PROV, ["-", "--", ":"]):
    for yr, c in ((2024, C24), (2025, C25)):
        s = p[(p.province == prov) & (p.year == yr)].sort_values("week")
        ax.plot(s.week, s.n_districts, color=c, ls=ls, lw=2)
    ax.annotate(prov, (48, s.n_districts.iloc[-1]), xytext=(6, 0), textcoords="offset points", fontsize=8, color=INK, va="center")
ax.set_xlim(22, 52); ax.set_ylabel("districts in table"); ax.set_xlabel("ISO week")
ax.set_title("Districts reporting each week (blue 2024, orange 2025). Balochistan swings, so use per-district rates", loc="left")
fig.tight_layout(); fig.savefig(OUT / "05_reporting_completeness.png", dpi=150); plt.close(fig)
print("ok")
