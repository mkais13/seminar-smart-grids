# Zürcher Wetter (1991-2025) untersuchen, um reale Referenzjahre für das
# Bedarfsprofil zu wählen. Vergleicht Jahre (Temperaturniveau, Heizgradtage) und
# lädt/cached die tägliche Temperatur (weather_zurich_daily.csv) für prepare_optimization_data.py.
#
# HINWEIS: Die Open-Meteo-Archivdaten sind ERA5-Reanalyse, keine Stationsmessung.
# Die Messdaten der MeteoSchweiz-Station Zürich-Fluntern könnten mit gleichen Spalten
# eingesetzt werden.

# %%
import json
import urllib.request

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.metadata import PATH_TO_METADATA
from energy_consumption.optimization_data import load_missions_with_dates

LATITUDE = 47.3769
LONGITUDE = 8.5417
START_YEAR = 1991
END_YEAR = 2025
HDD_BASE_C = 15.0  # Basistemperatur der Heizgradtage
CACHE_PATH = PATH_TO_METADATA.resolve().parent / "weather_zurich_daily.csv"
API_URL = (
    "https://archive-api.open-meteo.com/v1/archive"
    f"?latitude={LATITUDE}&longitude={LONGITUDE}"
    f"&start_date={START_YEAR}-01-01&end_date={END_YEAR}-12-31"
    "&daily=temperature_2m_mean,temperature_2m_min,temperature_2m_max"
    "&timezone=Europe%2FZurich"
)

# %% A: Laden / Herunterladen
if not CACHE_PATH.exists():
    request = urllib.request.Request(
        API_URL, headers={"User-Agent": "seminar-smart-grids-script"}
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = json.load(response)
    pd.DataFrame(payload["daily"]).rename(columns={"time": "date"}).to_csv(
        CACHE_PATH, index=False
    )
    print("Downloaded and cached:", CACHE_PATH)
weather_df = pd.read_csv(CACHE_PATH, parse_dates=["date"])
weather_df = weather_df.rename(
    columns={
        "temperature_2m_mean": "t_mean",
        "temperature_2m_min": "t_min",
        "temperature_2m_max": "t_max",
    }
)
weather_df["year"] = weather_df["date"].dt.year
weather_df["month"] = weather_df["date"].dt.month
print(weather_df.shape, weather_df["date"].min().date(), weather_df["date"].max().date())
print("Missing daily means:", int(weather_df["t_mean"].isna().sum()))

# %% B: Tabelle je Jahr
missions_df = load_missions_with_dates()
bus_years = set(range(missions_df["date"].min().year, missions_df["date"].max().year + 1))
print("Bus measurement period:", missions_df["date"].min().date(), "to", missions_df["date"].max().date())

weather_df["hdd"] = (HDD_BASE_C - weather_df["t_mean"]).clip(lower=0)
winter = weather_df[weather_df["month"].isin([12, 1, 2])]
year_table = weather_df.groupby("year").agg(
    mean_c=("t_mean", "mean"),
    std_c=("t_mean", "std"),
    min_c=("t_min", "min"),
    max_c=("t_max", "max"),
    frost_days=("t_mean", lambda s: int((s < 0).sum())),
    hdd=("hdd", "sum"),
)
# Mittel Dez.–Feb. nach Kalendermonaten innerhalb desselben Jahres (Dezember desselben Jahres)
year_table["winter_mean_c"] = winter.groupby("year")["t_mean"].mean()
coldest = year_table["mean_c"].idxmin()
warmest = year_table["mean_c"].idxmax()
most_hdd = year_table["hdd"].idxmax()
marks = []
for year in year_table.index:
    tags = []
    if year == coldest:
        tags.append("COLDEST")
    if year == warmest:
        tags.append("WARMEST")
    if year == most_hdd:
        tags.append("MOST_HDD")
    if year in bus_years:
        tags.append("BUS_PERIOD")
    marks.append(",".join(tags))
year_table["marks"] = marks
print(year_table.round(2).to_string())
print(f"Coldest {coldest}, warmest {warmest}, most HDD {most_hdd}")

# %% C: Statistik je Kalendertag über alle Jahre
by_day = weather_df.groupby([weather_df["date"].dt.month, weather_df["date"].dt.day])[
    "t_mean"
].agg(["count", "mean", "std"])
by_day.index.names = ["month", "day"]
# 29. Februar bleibt erhalten, hat aber nur ~1/4 der Beobachtungen (nur Schaltjahre)
print("Observations per day (min/max):", by_day["count"].min(), by_day["count"].max())
print("Feb 29 observations:", int(by_day.loc[(2, 29), "count"]))
print(by_day.round(2).head(10).to_string())

# %% D: Abbildungen
weather_df["doy"] = weather_df["date"].dt.day_of_year
weather_df["smooth"] = weather_df.groupby("year")["t_mean"].transform(
    lambda s: s.rolling(7, center=True, min_periods=1).mean()
)
fig, ax = plt.subplots(figsize=(12, 6))
for year, group in weather_df.groupby("year"):
    ax.plot(group["doy"], group["smooth"], color="grey", lw=0.5, alpha=0.6)
clim = weather_df.groupby("doy")["smooth"].agg(["mean", "std"])
ax.fill_between(
    clim.index,
    clim["mean"] - clim["std"],
    clim["mean"] + clim["std"],
    color="tab:blue",
    alpha=0.2,
    label="Climatological mean +/- 1 std",
)
ax.plot(clim.index, clim["mean"], color="tab:blue", lw=1.5)
for year, color, label in (
    (coldest, "tab:cyan", "coldest"),
    (warmest, "tab:red", "warmest"),
    (most_hdd, "tab:purple", "most HDD"),
):
    group = weather_df[weather_df["year"] == year]
    ax.plot(group["doy"], group["smooth"], color=color, lw=1.8, label=f"{year} ({label})")
ax.set(
    xlabel="Day of year",
    ylabel="Temperature, 7-day rolling mean [degC]",
    title="Zurich daily mean temperature, all years",
)
ax.legend()
plt.tight_layout()
plt.show()

fig, ax = plt.subplots(figsize=(12, 5))
ax.bar(year_table.index, year_table["hdd"], color="tab:orange")
ax.set(xlabel="Year", ylabel=f"Heating degree days (base {HDD_BASE_C:.0f} degC)",
       title="Heating degree days per year")
plt.tight_layout()
plt.show()

fig, ax = plt.subplots(figsize=(14, 5))
years = list(year_table.index)
ax.boxplot([weather_df.loc[weather_df["year"] == y, "t_mean"].dropna() for y in years],
           tick_labels=years)
ax.set(xlabel="Year", ylabel="Daily mean temperature [degC]",
       title="Daily mean temperature per year")
ax.tick_params(axis="x", rotation=90)
plt.tight_layout()
plt.show()
