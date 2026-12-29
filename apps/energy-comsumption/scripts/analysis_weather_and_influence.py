# ERGEBNIS (Messwerte aus einem Lauf dieses Skripts, ca. 1-6 Minuten; die Leistungsanalyse
# apps/power-optimization/analysis_optimization.py braucht < 1 Minute und liest die hier
# geschriebenen Dateien). Schwelle "irrelevant": Auslegungsleistung ändert sich in ALLEN
# Konfigurationen um < 2 % und der historische Effekt ist klein.
#
# Konfigurationen: S780 / S500 = Speicher 780 / 500 kWh ohne Zwischenladung; D780_n1_1h = 780 kWh
# mit einer 1-h-Zwischenladung (150 kW); D500_n2_1h = 500 kWh mit zwei 1-h-Zwischenladungen;
# jeweils 8 h Nachtladung und q95-Bedarf. Teil W (Wetterjahre) steht am Ende dieses Blocks.
#
# A. Historische Busstage (1129 Busstage, Energie je Busstag = Summe der Fahrten):
#   - Wochentag: Kruskal-Wallis H=46, p=3e-8, eta²_H=0.036 (klein); Fahrten je Busstag
#     eta²_H=0.048. Mittel Mo-Do 277-290 kWh, Fr 304, Sa 320, So 392 kWh (nur 68 Busstage);
#     q95 So 593 vs. Mo-Do 471-492 kWh. Werktag vs. Wochenende: 287 vs. 344 kWh (+20 %),
#     q95 491 vs. 595 kWh, Rang-biseriale Korrelation 0.24. Wochenende liegt HÖHER,
#     obwohl es weniger Fahrten je Busstag gibt (1.28 vs. 1.10): längere Fahrten.
#   - Monat: H=55, p=9e-8, eta²_H=0.039 (klein); Fahrten je Busstag eta²_H=0.011. Mittel
#     Sep 262 ... Nov/Dez 354 kWh, q95 Dez 621 vs. Apr 447 kWh.
#   - Temperatur (Zürcher Tagesmittel): Pearson r=-0.147 (R²=0.022), Spearman -0.134; je Fahrt
#     r=-0.120, Fahrten je Busstag r=0.017. Nach linearem Temperaturfit bleibt der Monat
#     signifikant (Residuen ~ Monat eta²_H=0.023, Wochentag 0.038).
#   - Erklärte Varianz (OLS): Temperatur 2.6 %, Wochentag 4.6 %, Monat 5.2 %,
#     Temperatur+Wochentag 6.9 %, +Monat 9.7 %. Alle Effekte klein, aber statistisch
#     signifikant; der Monatseffekt ist NICHT allein durch Temperatur erklärbar.
#     Die Mittelwerte (nicht die Streuung) unterscheiden sich; die Tagesstreuung (std
#     ca. 125 kWh) ist größer als jeder Gruppenunterschied.
#
# Stand 22.12.2026: Modell aus Kapitel 4 (NGBoost LogNormal/CRPS, Parameter in
# optimization_data.SELECTED_NGBOOST_PARAMETERS, Merkmale ohne Passagierzahl und
# Oberleitungsverfügbarkeit, inkl. Monat und Wochentag; Parameter nach erneutem Modellvergleich
# unverändert), Wetter Open-Meteo Modell ERA5, Bootstrap ohne Ausweichregel. Teil A hängt nicht
# vom Modell ab.
#
# Seit 22.12.2026 wird der Busstag mit mehr als 24 h Fahrzeit (Bus 183, 26.05.2022, 886 kWh) in
# allen Varianten nicht gezogen; Teil A beschreibt weiterhin alle 1129 Busstage.
#
# B. Bootstrap-Varianten (N=500 Designziehungen, Seed 42), Referenzjahr 2010, Änderung der
#    Auslegungsleistung gegenüber "current" (Wochentag + Monat +-1):
#                         S780    S500   D780_n1_1h  D500_n2_1h
#     weekday_only        -0.4 %   n/a    +0.7 %      +0.5 %
#     month_only          +0.9 %   n/a    +2.6 %      +2.9 %
#     unconditioned       -1.0 %   n/a    +0.1 %      -0.7 %
#     constant_temp.     -12.8 %   n/a   -15.1 %     -23.1 %
#   Über alle drei Jahre: weekday_only/month_only/unconditioned höchstens 4.5 % (month_only,
#   D500_n2, 2022); constant_temperature bis -36.2 % (D500_n2, 2022). S500 ist in allen
#   Varianten/Jahren unzulässig, alle anderen Konfigurationen sind in allen Varianten zulässig.
#   Mittlere Jahresenergie (2010): weekday_only +1.6 %, month_only -3.1 %, unconditioned
#   -1.7 %, constant_temperature +1.4 %; Mittel der Tages-q95 +0.9 ... +2.0 %; Maximum der
#   Tages-q95 -2.9 ... -11.7 % (current hat die extremsten Tagesmaxima).
#
# B2. Seed-Replikate (Jahr 2010, Seeds 1..5, N=500). Mittel +- Std über Seeds:
#                       S780          D780_n1_1h    D500_n2_1h    max q95        mittl. q95
#     current           79.59+-0.52   59.05+-0.19    41.28+-0.23   705.7+- 9.5    525.9+-0.5
#     weekday_only      78.96+-0.28   59.27+-0.26    41.31+-0.27   687.2+- 1.6    536.4+-0.6
#     month_only        79.99+-0.22   60.60+-0.21    42.40+-0.21   662.3+- 2.9    532.2+-0.5
#     unconditioned     79.06+-0.22   59.58+-0.10    41.44+-0.19   656.8+- 4.1    537.3+-0.3
#     constant_temp.    69.40+-0.14   50.28+-0.14    31.84+-0.14   629.8+- 7.2    530.8+-0.4
#   (S500 in allen 25 Läufen unzulässig, sonst keine unzulässigen Läufe.)
#   Entscheidung |Differenz zu current| > 2 * gepoolte Std (diff/std in Klammern):
#     weekday_only:  S780 -0.8 % (-1.5), D780_n1 +0.4 % (0.9), D500_n2 +0.1 % (0.2): KEIN Effekt
#     month_only:    S780 +0.5 % (1.0) kein Effekt; D780_n1 +2.6 % (7.9), D500_n2 +2.7 % (5.1) echt
#     unconditioned: S780 -0.7 % (-1.3), D500_n2 +0.4 % (0.8) kein Effekt; D780_n1 +0.9 % (3.5) echt
#     constant_temp.: -12.8 / -14.9 / -22.9 %, diff/std 27-53: eindeutig echt.
#   => Mit dem Modell aus Kapitel 4 (Monat und Wochentag sind Modellmerkmale) ändert die
#   Wochentag-/Monatsbedingung des Bootstraps die Auslegung kaum noch (|Effekt| <= 2.7 %, die
#   Leistung ist ohne die Bedingung eher leicht HÖHER). Die Temperatur bleibt der stärkste Effekt.
#
# C. Referenzjahre (Auslegungsleistung kW, daily_demand_<jahr>.csv, q95, 8 h): Kein Jahr ist
#   durchgehend maßgebend (S780: 80.2/79.5/80.3 für 1996/2010/2022; D780_n1: 59.0/59.5/58.9;
#   D500_n2: 41.4/41.6/41.6). Unterschied höchstens 1.1 %, etwa so groß wie das Seed-Rauschen.
#   Ausgelegt wird deshalb nur für 2010 (meiste Eistage).
#
# D. Depotmodell vs. "Zwischenenergie E=n*150*t abziehen" (q95-Profil 2010, 8 h Nacht):
#   20 von 24 Fällen beidseitig zulässig; davon 16 identisch (Abweichung 0.0 %), 4 weichen ab
#   (-75 bis -80 %: n=2, t=2, E=600 kWh > Tagesbedarf an 292 Tagen). Zulässigkeit stimmt in
#   allen 24 Fällen überein. Abweichung entsteht, wenn E > Tagesbedarf: die Subtraktion kappt
#   den Bedarf auf 0 und verschenkt den Überschuss; im Depotmodell muss das erste Segment aus
#   der Nachtladung + Übertrag gedeckt werden, die Zwischenladung hilft erst ab Segment 1.
#   Für E <= Tagesbedarf ist die Subtraktion gleichwertig.
#
# W. Referenzjahre (Teil W1/W2, Zürich 1991-2025, Open-Meteo Modell ERA5): 1996 ist das
#   kälteste Jahr (Mittel 8.80 Grad C), 2010 hat die meisten Eistage (Tagesmaximum < 0 Grad C:
#   30, vor 2005 mit 22; Jahresmittel 9.02 Grad C), 2022 ist das wärmste Jahr (11.65 Grad C,
#   knapp vor 2023 mit 11.63). Der Bus-Messzeitraum 2019-2022 enthält nur 2022 als
#   Referenzjahr; 1996 und 2010 liegen außerhalb und dienen als kalte Temperaturszenarien.
#
# ENTSCHEIDUNG (Parameter-Relevanz, aus Teil A-D und den Code-Prüfungen)
#   BEHALTEN:
#   - Temperatur (Zürcher Tagesmittel): -13 bis -36 % Auslegungsleistung, wenn sie entfällt.
#   - Wochentag und Monat +-1 als Bedingung des Bootstraps: historisch klein, aber signifikant
#     (Teil A). Mit dem Modell aus Kapitel 4 ändern sie die Auslegung nur noch um <= 2.7 %
#     (Teil B2); die Bedingung bleibt, weil sie die Tagesstruktur (Fahrten je Busstag,
#     Einsatzmuster) realistisch hält und kaum etwas kostet. (Entscheidung neu prüfen.)
#   - Referenzjahre 1996/2010/2022: Auslegungsjahr ist 2010, die beiden anderen dienen nur dem
#     Vergleich (Abweichung höchstens 1.1 %).
#   - Quantile 50/90/95/100, Depotmodell (Nachtleistung per Bisektion plus feste Zwischen-
#     ladungen) und evaluate_design.
#   ENTFERNT (Kernel und Ergebnis, Zahlen aus analysis_optimization.py bzw. früherem Lauf):
#   - MIN_POOL-Ausweichregel (Pool < 10 Busstage -> nur Wochentag): am 21.12.2026 entfernt;
#     betraf nur die Sonntage im Januar (Pool 9 Busstage, 4-5 Daten je Jahr).
#   - Gamma-NGBoost mit festen Parametern: durch das Modell aus Kapitel 4 ersetzt.
#   - StorageParams.charging_profile: wirkte nur über die Summe der 24 Werte (Ladestunden h);
#     die Form war ohne Einfluss (Leistung skaliert exakt mit 1/h). Ersetzt durch night_hours.
#   - extra_capacity_kwh: war überall 0 (nur CLI-Platzhalter und Tests); entfernt.
#   - intermediate_charging_factor (Kapazität x2/x3, ein Segment je Tag): zu optimistisch.
#     q95, 8 h, Kapazitäten 534/588/712/777 kWh: Auslegungsleistung 74.3-77.7 kW für jede
#     Kapazität (x2: 77.7/77.4/76.7/76.4; x3: 76.2/75.8/74.8/74.3), weil der
#     vergrößerte Speicher über Tage puffert und Zwischenladung gar nicht modelliert wird. Das
#     Depotmodell mit realer Kapazität liefert bei 777 kWh 59.5 kW (n=1, 1 h) und 40.2 kW
#     (n=2, 1 h).
#   - Generisches Segmentmodell (charging_shares 0.75/0.125/0.125, demand_shares 1/k): teilte
#     dieselbe Nachtleistung P auf Nacht- und Zwischenladung auf und brauchte deshalb viel zu
#     große Leistungen (Zahlen aus dem Lauf vor der Bereinigung, altes Gamma-Modell, q95, 8 h):
#     2 Segmente 350 kWh unzulässig, 500: 272.0 kW, 600: 172.0, 780: 84.3; 3 Segmente 350:
#     211.0, 500: 136.0, 600: 89.6, 780: 83.0 kW. Vom Depotmodell fachlich abgelöst.
#   - optimize_charging_power_iterative (Template-Iteration): überschießt; Beispiel Bedarf
#     10, 100, 10, 10, 10 bei h = 1: 82 statt 55 kW. Auf q95-Profilen 2.0-3.3 % über der
#     Bisektion bei 780 kWh, 0.6-4.4 % bei 1000 kWh. Als kleine Vergleichsfunktion in
#     analysis_optimization.py erhalten.
#   - add_speed_feature / OPTIMIZATION_TRAINING_COLUMNS / train_ngboost_model_optimization.py
#     (roadTime durch Geschwindigkeit ersetzt): schlechter, MAE 17.68 gegen 16.04 kWh,
#     konforme 95-%-Abdeckung 0.924 gegen 0.963 (analysis_data_and_model.py, Teil D2, altes
#     Gamma-Modell).
#   - Subtraktion der Zwischenenergie vom Tagesbedarf anstelle des Depotmodells bleibt nur
#     als Vergleich (analysis_optimization.py): identisch, solange E <= Tagesbedarf; -75 bis
#     -80 % zu niedrig, wenn E > Tagesbedarf (2 x 2 h x 150 kW = 600 kWh).

# %% Hinweise
# Teil W: Vergleich der Zürcher Wetterjahre (Jahresmittel, Eistage) zur Wahl der
#   Referenzjahre. Die Open-Meteo-Archivdaten sind ERA5-Reanalyse, keine Stationsmessung.
# Teil A: Welche Einflussparameter (Wochentag, Monat/Jahreszeit, Temperatur) beeinflussen den
#   Tagesbedarf in den historischen Busstagen?
# Teil B/B2: Bootstrap-Varianten je Referenzjahr bzw. Seed-Replikate. Schreibt
#   dataset/analysis_bootstrap_<variante>_<jahr>.csv und
#   dataset/analysis_seed_<variante>_<jahr>_seed<seed>.csv (Spalten date, energy_q95_kwh);
#   die Auswertung der Auslegungsleistung steht in apps/power-optimization/analysis_optimization.py.
# Es wird nichts an der Pipeline geändert. Laufzeit ca. 8 Minuten (Teile B und B2).

# %%
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.datasets import TARGET_COLUMN_NAME, TRAINING_COLUMNS
from energy_consumption.optimization_data import (
    DATASET_DIR,
    MAX_OPERATING_HOURS,
    add_bus_days,
    bootstrap_daily_energy,
    load_model_data_with_dates,
    load_zurich_daily_weather,
    train_mission_model,
)
from scipy import stats

REFERENCE_YEARS = [1996, 2010, 2022]
N_SAMPLES = 500  # Designziehungen je Datum
SEED = 42
REPLICATE_SEEDS = [1, 2, 3, 4, 5]  # Teil B2: Seed-Replikate (Jahr 2010)
REPLICATE_YEAR = 2010
SEASON_WINDOW_MONTHS = 1
QUANTILE = 0.95
WEEKDAY_NAMES = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
# Variante -> Argumente von bootstrap_daily_energy
VARIANTS = {
    "current": {"condition_on_weekday": True, "month_window": SEASON_WINDOW_MONTHS},
    "weekday_only": {"condition_on_weekday": True, "month_window": None},
    "month_only": {"condition_on_weekday": False, "month_window": SEASON_WINDOW_MONTHS},
    "unconditioned": {"condition_on_weekday": False, "month_window": None},
    "constant_temperature": {
        "condition_on_weekday": True,
        "month_window": SEASON_WINDOW_MONTHS,
        "use_annual_mean_temperature": True,
    },
}
start_time = time.time()

# %% W1: Wetterjahre, Tabelle je Jahr
weather_df = load_zurich_daily_weather().reset_index()
weather_df = weather_df.rename(
    columns={
        "temperature_2m_mean": "t_mean",
        "temperature_2m_min": "t_min",
        "temperature_2m_max": "t_max",
    }
)
weather_df["year"] = weather_df["date"].dt.year
print(weather_df.shape, weather_df["date"].min().date(), weather_df["date"].max().date())
print("Missing daily means:", int(weather_df["t_mean"].isna().sum()))

prepared_df, missions_df = load_model_data_with_dates()
bus_years = set(range(missions_df["date"].min().year, missions_df["date"].max().year + 1))

year_table = weather_df.groupby("year").agg(
    mean_c=("t_mean", "mean"),
    std_c=("t_mean", "std"),
    min_c=("t_min", "min"),
    max_c=("t_max", "max"),
    ice_days=("t_max", lambda s: int((s < 0).sum())),  # Eistag: Tagesmaximum < 0 Grad C
)
coldest = year_table["mean_c"].idxmin()
warmest = year_table["mean_c"].idxmax()
most_ice_days = year_table["ice_days"].idxmax()
year_table["marks"] = [
    ",".join(
        [
            tag
            for condition, tag in (
                (year == coldest, "COLDEST"),
                (year == warmest, "WARMEST"),
                (year == most_ice_days, "MOST_ICE_DAYS"),
                (year in bus_years, "BUS_PERIOD"),
            )
            if condition
        ]
    )
    for year in year_table.index
]
print(year_table.round(2).to_string())
print(f"Coldest {coldest}, warmest {warmest}, most ice days {most_ice_days}")

# %% W2: Abbildungen
weather_df["day_of_year"] = weather_df["date"].dt.day_of_year
weather_df["smooth"] = weather_df.groupby("year")["t_mean"].transform(
    lambda s: s.rolling(7, center=True, min_periods=1).mean()
)
fig, ax = plt.subplots(figsize=(12, 6))
for _, group in weather_df.groupby("year"):
    ax.plot(group["day_of_year"], group["smooth"], color="grey", lw=0.5, alpha=0.6)
climate = weather_df.groupby("day_of_year")["smooth"].agg(["mean", "std"])
ax.fill_between(
    climate.index,
    climate["mean"] - climate["std"],
    climate["mean"] + climate["std"],
    color="tab:blue",
    alpha=0.2,
    label="Climatological mean +/- 1 std",
)
ax.plot(climate.index, climate["mean"], color="tab:blue", lw=1.5)
for year, color, label in (
    (coldest, "tab:cyan", "coldest"),
    (warmest, "tab:red", "warmest"),
    (most_ice_days, "tab:purple", "most ice days"),
):
    group = weather_df[weather_df["year"] == year]
    ax.plot(group["day_of_year"], group["smooth"], color=color, lw=1.8, label=f"{year} ({label})")
ax.set(
    xlabel="Day of year",
    ylabel="Temperature, 7-day rolling mean [degC]",
    title="Zurich daily mean temperature, all years",
)
ax.legend()
plt.tight_layout()
plt.show()

fig, axes = plt.subplots(1, 2, figsize=(16, 5))
axes[0].bar(year_table.index, year_table["ice_days"], color="tab:orange")
axes[0].set(
    xlabel="Year",
    ylabel="Ice days (daily maximum < 0 degC)",
    title="Ice days per year",
)
years = list(year_table.index)
axes[1].boxplot(
    [weather_df.loc[weather_df["year"] == year, "t_mean"].dropna() for year in years],
    tick_labels=years,
)
axes[1].set(xlabel="Year", ylabel="Daily mean temperature [degC]", title="Daily mean per year")
axes[1].tick_params(axis="x", rotation=90)
plt.tight_layout()
plt.show()

# %% A0: Historische Busstage mit Zürcher Temperatur
weather_mean_c = weather_df.set_index("date")["t_mean"]
all_bus_days_df = add_bus_days(missions_df)
bus_days_df = all_bus_days_df.copy()
bus_days_df["temperature_c"] = weather_mean_c.reindex(bus_days_df["date"]).to_numpy()
print("\nBusstage:", len(bus_days_df), "ohne Wetter:", int(bus_days_df["temperature_c"].isna().sum()))
bus_days_df = bus_days_df.dropna(subset=["temperature_c"]).copy()


def summarize(group_column: str, labels=None) -> pd.DataFrame:
    """Anzahl, Mittel, Std, q95 der Tagesenergie und der Fahrten je Busstag je Gruppe."""
    grouped = bus_days_df.groupby(group_column)
    table = pd.DataFrame(
        {
            "count": grouped.size(),
            "energy_mean": grouped["energy_kwh"].mean(),
            "energy_std": grouped["energy_kwh"].std(),
            "energy_q95": grouped["energy_kwh"].quantile(QUANTILE),
            "missions_mean": grouped["n_missions"].mean(),
            "missions_std": grouped["n_missions"].std(),
            "missions_q95": grouped["n_missions"].quantile(QUANTILE),
        }
    )
    if labels is not None:
        table.index = labels
    return table


def kruskal_with_effect(values: pd.Series, groups: pd.Series) -> tuple[float, float, float]:
    """Kruskal-Wallis: (H, p-Wert, eta²_H = (H - k + 1) / (n - k))."""
    samples = [group.to_numpy() for _, group in values.groupby(groups)]
    h_statistic, p_value = stats.kruskal(*samples)
    k, n = len(samples), len(values)
    return float(h_statistic), float(p_value), float((h_statistic - k + 1) / (n - k))


# %% A1: je Wochentag und Monat
print("\n=== A: Historische Busstage ===")
print("\nJe Wochentag:")
print(summarize("weekday", WEEKDAY_NAMES).round(2).to_string())
print("\nJe Monat:")
print(summarize("month").round(2).to_string())

# %% A2: Kruskal-Wallis, Effektstärken
rows = {}
for target_name, column in (("Tagesenergie", "energy_kwh"), ("Fahrten je Busstag", "n_missions")):
    for factor_name in ("weekday", "month"):
        rows[f"{target_name} ~ {factor_name}"] = kruskal_with_effect(
            bus_days_df[column], bus_days_df[factor_name]
        )
print("\nKruskal-Wallis (eta²_H: <0.01 vernachlässigbar, 0.01-0.06 klein, 0.06-0.14 mittel):")
print(pd.DataFrame(rows, index=["H", "p", "eta2_H"]).T.to_string(float_format="{:.4g}".format))

is_weekend = bus_days_df["weekday"] >= 5
for column in ("energy_kwh", "n_missions"):
    weekday_values = bus_days_df.loc[~is_weekend, column]
    weekend_values = bus_days_df.loc[is_weekend, column]
    u_statistic, p_value = stats.mannwhitneyu(weekday_values, weekend_values)
    rank_biserial = 2 * u_statistic / (len(weekday_values) * len(weekend_values)) - 1
    print(
        f"\nWerktag vs. Wochenende ({column}): Mittel {weekday_values.mean():.2f} vs. "
        f"{weekend_values.mean():.2f} "
        f"(Verhältnis {weekend_values.mean() / weekday_values.mean():.3f}), "
        f"q95 {weekday_values.quantile(QUANTILE):.2f} vs. {weekend_values.quantile(QUANTILE):.2f}, "
        f"Mann-Whitney p={p_value:.3g}, Rang-biseriale Korrelation={rank_biserial:.3f}"
    )
print(
    "Anteil Wochenend-Busstage:",
    round(float(is_weekend.mean()), 3),
    "| Sa:",
    round(float((bus_days_df["weekday"] == 5).mean()), 3),
    "So:",
    round(float((bus_days_df["weekday"] == 6).mean()), 3),
)

# %% A3: Temperatur
energy = bus_days_df["energy_kwh"]
temperature = bus_days_df["temperature_c"]
pearson = stats.pearsonr(temperature, energy)
spearman = stats.spearmanr(temperature, energy)
print(
    f"\nKorrelation Tagesenergie ~ Zürcher Tagesmitteltemperatur: Pearson r={pearson[0]:.3f} "
    f"(R²={pearson[0] ** 2:.3f}), Spearman rho={spearman[0]:.3f}"
)
# Je Busstag kann auch die Fahrtenzahl die Energie treiben: Temperatureffekt je Fahrt
pearson_missions = stats.pearsonr(temperature, bus_days_df["n_missions"])
print(f"Korrelation Fahrten je Busstag ~ Temperatur: Pearson r={pearson_missions[0]:.3f}")
pearson_per_mission = stats.pearsonr(temperature, energy / bus_days_df["n_missions"])
print(f"Korrelation Energie je Fahrt ~ Temperatur: Pearson r={pearson_per_mission[0]:.3f}")

# einfacher Fit Energie ~ Temperatur (linear und quadratisch), Residuen je Monat/Wochentag
for degree in (1, 2):
    coefficients = np.polyfit(temperature, energy, degree)
    residual = energy - np.polyval(coefficients, temperature)
    print(f"\nFit Energie ~ Temperatur (Grad {degree}): R²={1 - residual.var() / energy.var():.3f}")
    h_month = kruskal_with_effect(residual, bus_days_df["month"])
    h_weekday = kruskal_with_effect(residual, bus_days_df["weekday"])
    print(
        f"  Residuen ~ Monat: H={h_month[0]:.1f}, p={h_month[1]:.3g}, eta²_H={h_month[2]:.3f} | "
        f"Residuen ~ Wochentag: H={h_weekday[0]:.1f}, p={h_weekday[1]:.3g}, "
        f"eta²_H={h_weekday[2]:.3f}"
    )


def explained_variance(design: pd.DataFrame) -> float:
    """Anteil erklärter Varianz der Tagesenergie (OLS mit Achsenabschnitt)."""
    matrix = np.column_stack([np.ones(len(design)), design.to_numpy(dtype=float)])
    coefficients, *_ = np.linalg.lstsq(matrix, energy.to_numpy(), rcond=None)
    residual = energy.to_numpy() - matrix @ coefficients
    return float(1 - residual.var() / energy.var())


temperature_terms = pd.DataFrame({"t": temperature, "t2": temperature**2})
weekday_dummies = pd.get_dummies(bus_days_df["weekday"], prefix="wd", drop_first=True)
month_dummies = pd.get_dummies(bus_days_df["month"], prefix="m", drop_first=True)
r2_table = pd.Series(
    {
        "Temperatur (quadratisch)": explained_variance(temperature_terms),
        "Wochentag": explained_variance(weekday_dummies),
        "Monat": explained_variance(month_dummies),
        "Temperatur + Wochentag": explained_variance(
            pd.concat([temperature_terms, weekday_dummies], axis=1)
        ),
        "Temperatur + Monat": explained_variance(
            pd.concat([temperature_terms, month_dummies], axis=1)
        ),
        "Temperatur + Wochentag + Monat": explained_variance(
            pd.concat([temperature_terms, weekday_dummies, month_dummies], axis=1)
        ),
    },
    name="R2",
)
print("\nErklärte Varianz der Tagesenergie je Busstag (OLS):")
print(r2_table.round(3).to_string())

# %% B0: Modell und Bootstrap-Layout (wie prepare_optimization_data.py)
features = prepared_df[TRAINING_COLUMNS]
model = train_mission_model(features, prepared_df[TARGET_COLUMN_NAME])
mission_order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
feature_values = features.to_numpy()[mission_order]
print(f"\nModell trainiert, Laufzeit bisher {time.time() - start_time:.0f} s")


def run_variant(variant_name: str, year: int, seed: int, output_prefix: str) -> dict:
    """Bootstrap einer Variante für ein Jahr; schreibt die q95-Tageswerte, gibt Kennzahlen zurück."""
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    daily_temperature_c = weather_mean_c.reindex(dates).to_numpy()
    settings = dict(VARIANTS[variant_name])
    constant_temperature = None
    if settings.pop("use_annual_mean_temperature", False):
        constant_temperature = float(daily_temperature_c.mean())
    bootstrap = bootstrap_daily_energy(
        model,
        feature_values,
        all_bus_days_df["n_missions"].to_numpy(),
        all_bus_days_df["weekday"].to_numpy(),
        all_bus_days_df["month"].to_numpy(),
        dates,
        daily_temperature_c,
        np.random.default_rng(seed),
        N_SAMPLES,
        temperature_override_c=constant_temperature,
        bus_day_in_pool=all_bus_days_df["operating_hours"].to_numpy() <= MAX_OPERATING_HOURS,
        **settings,
    )
    q95 = np.quantile(bootstrap.daily_samples, QUANTILE, axis=1)
    pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "energy_q95_kwh": q95}).to_csv(
        DATASET_DIR / f"{output_prefix}.csv", index=False
    )
    print(f"{output_prefix}: fertig ({time.time() - start_time:.0f} s)")
    return {
        "mean_energy_kwh": bootstrap.daily_samples.mean(),
        "mean_q95_kwh": q95.mean(),
        "max_q95_kwh": q95.max(),
    }


# %% B1: Bootstrap-Varianten je Referenzjahr (Seed 42)
summary_rows = []
for year in REFERENCE_YEARS:
    for variant_name in VARIANTS:
        row = run_variant(variant_name, year, SEED, f"analysis_bootstrap_{variant_name}_{year}")
        summary_rows.append({"year": year, "variant": variant_name, **row})

summary_df = pd.DataFrame(summary_rows).set_index(["year", "variant"])
current_df = summary_df.xs("current", level="variant")
for column in ("mean_energy_kwh", "mean_q95_kwh", "max_q95_kwh"):
    summary_df[f"{column}_vs_current_%"] = [
        100 * (value / current_df.loc[year, column] - 1)
        for (year, _), value in summary_df[column].items()
    ]
print(f"\n=== B: Bootstrap-Varianten (N={N_SAMPLES} Designziehungen je Datum, Seed {SEED}) ===")
print(summary_df.round(2).to_string())

# %% B2: Seed-Replikate (Seed-Rauschen vs. Variantenunterschied)
# Je Variante und Seed ein eigener Bootstrap für REPLICATE_YEAR; die Auswertung der
# Auslegungsleistung (Mittel +- Std über Seeds, Entscheidung > 2 Std) steht in
# apps/power-optimization/analysis_optimization.py.
replicate_rows = []
for variant_name in VARIANTS:
    for seed in REPLICATE_SEEDS:
        prefix = f"analysis_seed_{variant_name}_{REPLICATE_YEAR}_seed{seed}"
        row = run_variant(variant_name, REPLICATE_YEAR, seed, prefix)
        replicate_rows.append({"variant": variant_name, "seed": seed, **row})
print(f"\n=== B2: Seed-Replikate {REPLICATE_YEAR} (Mittel +- Std über {len(REPLICATE_SEEDS)} Seeds) ===")
print(
    pd.DataFrame(replicate_rows)
    .groupby("variant", sort=False)[["mean_energy_kwh", "mean_q95_kwh", "max_q95_kwh"]]
    .agg(["mean", "std"])
    .round(2)
    .to_string()
)
print(f"\nGesamtlaufzeit: {time.time() - start_time:.0f} s")
