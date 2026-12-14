# Ergebnis (Messwerte; Lauf dieses Skripts ca. 130 s, Leistungsanalyse
# apps/power-optimization/analysis_influence_power.py < 2 s). Schwelle "irrelevant":
# Auslegungsleistung ändert sich in ALLEN Konfigurationen um < 2 % und der historische
# Effekt ist klein.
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
# B. Bootstrap-Varianten (N=500 Designziehungen, Seed 42), Referenzjahr 2010, Änderung der
#    Auslegungsleistung gegenüber "current" (Wochentag + Monat +-1):
#                         S780    S500   D780_n1_1h  D500_n2_1h
#     weekday_only        -4.5 %   n/a    -0.1 %      -6.1 %
#     month_only          -4.0 %   n/a    +1.2 %      -5.0 %
#     unconditioned       -5.0 %   n/a    +0.2 %      -6.4 %
#     constant_temp.     -15.2 %   n/a   -13.8 %     -24.8 %
#   Über alle drei Jahre bis -8.7 % (weekday_only, D500_n2, 1996), 2022: S780 und D500_n2
#   bei "current" unzulässig (q95-Maximum eines Tages 800 kWh > 780 kWh), die Varianten
#   sind zulässig. S500 ist in allen Varianten/Jahren unzulässig (Tagesbedarf > 500 kWh).
#   Mittlere Jahresenergie: weekday_only +1.4 %, month_only -3.4 %, unconditioned -2.0 %,
#   constant_temperature +2.3 % (2010); Mittel der Tages-q95 nur +0.5 ... +3.2 %; das Maximum
#   der Tages-q95 ändert sich bis -13 % (Ausreißer-/Poolgrößeneffekt: der Monatsfilter
#   verkleinert den Pool, die Maxima der Tages-q95 sind dann extremer).
#   => Wochentag/Monat-Bedingung ändert die Auslegung bei Speicher 780 kWh bzw. 2 Zwischen-
#   ladungen um 4-9 % (> 2 %), bei D780_n1 um < 1.2 %: NICHT "irrelevant" nach Schwelle.
#   Die Richtung ist konservativ-teuer (current ist die höhere Leistung), ein Teil davon
#   ist Pool-Rauschen (kleine Pools, Fallback). Die Temperatur ist der stärkste Effekt
#   (-14 bis -26 %): NICHT irrelevant, behalten.
#
# B2. Seed-Replikate (Jahr 2010, Seeds 1..5, N=500; Lauf 345 s gesamt). Mittel +- Std über Seeds:
#                       S780          D780_n1_1h    D500_n2_1h    max q95        mittl. q95
#     current           88.87+-0.51*  64.45+-0.15    50.19+-0.36   760.9+-15.2    561.4+-0.5
#     weekday_only      85.13+-0.82   64.63+-0.34    46.60+-0.35   753.7+- 7.1    570.5+-0.6
#     month_only        84.61+-0.34   65.00+-0.26    46.95+-0.33   707.4+- 6.1    564.7+-0.7
#     unconditioned     83.74+-0.20   64.52+-0.20    46.13+-0.21   701.4+- 6.4    570.6+-0.7
#     constant_temp.    74.53+-0.17   55.43+-0.04    36.89+-0.04   699.1+- 8.4    580.1+-0.2
#   (* current S780: 1 von 5 Läufen unzulässig, Mittel/Std über 4 zulässige; S500 in allen
#   25 Läufen unzulässig; sonst keine unzulässigen Läufe.) Das Seed-Rauschen der Leistung
#   beträgt 0.04-0.8 kW (0.1-1.0 %), das Rauschen von max q95 7-15 kWh (1-2 %). Die Differenz
#   kommt bei Seed 42 (87.93) vs. CSV (89.57, N=1000 Ziehungen statt 500) aus Rauschen der
#   Extremwerte (Maximum der Tages-q95 nahe Kapazität 780: Std 15 kWh), liegt aber innerhalb
#   der Größenordnung der Std von "current" (Mittel 88.9 +- 0.5, ein Lauf unzulässig).
#   Entscheidung |Differenz zu current| > 2 * gepoolte Std (diff/std in Klammern):
#     weekday_only:  S780 -4.2 % echt (-5.5), D500_n2 -7.2 % echt (-10.1), D780_n1 +0.3 % KEIN
#                    echter Effekt (0.7)
#     month_only:    S780 -4.8 % echt (-9.8), D500_n2 -6.4 % echt (-9.3), D780_n1 +0.9 % echt
#                    aber < 2 % (2.6)
#     unconditioned: S780 -5.8 % echt (-13.3), D500_n2 -8.1 % echt (-13.6), D780_n1 +0.1 % KEIN
#                    echter Effekt (0.4)
#     constant_temp.: -16 / -14 / -26.5 %, diff/std 38-84: eindeutig echt.
#   => Die Effekte von Wochentag/Monat bei S780 und D500_n2 (4-8 %) sind 5-14 Std groß,
#   also NICHT Seed-Rauschen. Nur D780_n1 (0.1-0.9 %) liegt unter der 2-%-Schwelle.
#   Nebenbefund: Die Variante "current" ist die höchste (konservativste); die Unterschiede
#   entstehen v. a. über das Maximum der Tages-q95 (current 761 vs. 701-754 kWh), nicht über
#   das Mittel (current ist dort sogar die niedrigste: +0.6 bis +1.6 % für die Varianten).
#
# C. Referenzjahre (Auslegungsleistung kW, daily_demand_<jahr>.csv): 2010 ist in allen
#   zulässigen Konfigurationen maßgebend (S780: 87.6/89.6/87.2 für 1996/2010/2022;
#   D780_n1: 64.1/64.3/63.4; D500_n2: 48.8/50.8/48.5). 1996 und 2022 liegen 0.3-4.6 %
#   darunter, im Mittel < 3 %: 1996 und 2022 ändern die Auslegung in D780_n1 um < 1.4 %,
#   aber bei S780/D500_n2 um 2.3-4.6 %. Nur 2010 würde die Auslegung bis auf ~5 % treffen.
#
# D. Depotmodell vs. "Zwischenenergie E=n*150*t abziehen" (q95-Profil 2010, 8 h Nacht):
#   13 von 24 Fällen beidseitig zulässig; davon 9 identisch (Abweichung 0.0 %), 4 weichen ab
#   (-31 bis -36 %: n=2, t=2, E=600 kWh > Tagesbedarf an 231 Tagen). Zulässigkeit stimmt in
#   allen 24 Fällen überein (11 unzulässig in beiden, nach Kapazität: Segmentbedarf bzw.
#   Bedarf-E > C). Abweichung entsteht, wenn E > Tagesbedarf: die Subtraktion kappt den Bedarf
#   auf 0 und verschenkt den Überschuss; im Depotmodell muss das erste Segment aus der
#   Nachtladung + Übertrag gedeckt werden, die Zwischenladung hilft erst ab Segment 1.
#   Für E <= Tagesbedarf (praktisch alle realistischen Fälle) ist die Subtraktion
#   gleichwertig; E > Segmentbedarf (231-365 Tage) allein verursacht keine Abweichung.
#
# E. Code-Fakten (im Code geprüft):
#   - StorageParams.charging_profile: wirkt nur über die Summe (effective_hours,
#     optimization.py _build_simulation_setup); die Form der 24 Werte ist egal (nur
#     Validierung: Länge 24, Werte in [0, 1]).
#   - extra_capacity_kwh: Standard 0; nur über CLI --extra-capacity (main.py) und
#     Parameter von depot_intermediate_params durchgereicht; nirgends ungleich 0 außer in Tests.
#   - intermediate_charging_factor / default_charging_shares (Segmentmodell): nur im
#     Nicht-Depot-Pfad (main.py --segments/--factors, scenario_analysis.py); Standard
#     Faktor 1; das Depotmodell (feste Zwischenladung) ersetzt es fachlich, der Faktor ist
#     laut Doku "optimistisch, nur Vergleich".
#   - optimize_charging_power_iterative: nur Vergleichsspalte in main.py (überschießt,
#     unterstützt keine festen Ladungen).
#   - MIN_POOL-Fallback (Pool < 10 Busstage -> nur Wochentag): 4 / 5 / 5 von 365 Tagen in
#     1996 / 2010 / 2022 (Variante current).
#
# Empfehlung: Keinen Parameter entfernen, der die Schwelle (< 2 % in allen Konfigurationen)
# verfehlt. Wochentag und Monat: Effekt 4-8 % auf S780/D500_n2, nach Seed-Replikaten (B2)
# 5-14 Std groß, also kein Seed-Rauschen -> nach Schwelle relevant (historisch klein,
# eta² 0.04); nur in D780_n1 < 2 %. Temperatur: relevant. Unter der Schwelle liegen:
# Code-Parameter extra_capacity_kwh, charging_profile-Form, MIN_POOL-Fallback (ca. 1 % der
# Tage), Faktor/Segmentmodell (Legacy), iterative Variante, sowie die Subtraktion
# anstelle des Depotmodells für E <= Tagesbedarf.

# %% Hinweise
# Quantifiziert, welche Einflussparameter der Pipeline (Wochentag, Monat/Jahreszeit,
# Temperatur) den Tagesbedarf tatsächlich beeinflussen. Es wird nichts an der Pipeline
# geändert. Teil A: historische Busstage; Teil B: Bootstrap-Varianten je Referenzjahr
# (schreibt dataset/analysis_bootstrap_<variante>_<jahr>.csv für die Leistungsanalyse).
# explore_weather_zurich.py und prepare_optimization_data.py müssen vorher gelaufen sein.

# %%
import time

import numpy as np
import pandas as pd
from energy_consumption.metadata import (
    PATH_TO_METADATA,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
)
from energy_consumption.optimization_data import (
    bootstrap_daily_energy,
    load_model_data_with_dates,
    train_mission_model,
)
from ngboost.distns import Gamma
from scipy import stats

REFERENCE_YEARS = [1996, 2010, 2022]
N_SAMPLES = 500  # Designset je Datum (wie prepare_optimization_data.py)
SEED = 42
REPLICATE_SEEDS = [1, 2, 3, 4, 5]  # Teil B2: Seed-Replikate (Jahr 2010)
REPLICATE_YEAR = 2010
MIN_POOL = 10
SEASON_WINDOW_MONTHS = 1
QUANTILE = 0.95
WEEKDAY_NAMES = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
DATASET_DIR = PATH_TO_METADATA.resolve().parent
WEATHER_PATH = DATASET_DIR / "weather_zurich_daily.csv"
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

# %% A0: Daten laden
prepared_df, missions_df = load_model_data_with_dates()
missions_df["bus_day"] = missions_df.groupby(["busNumber", "date"]).ngroup()
bus_days_df = missions_df.groupby("bus_day").agg(
    date=("date", "first"),
    weekday=("weekday", "first"),
    month=("month", "first"),
    n_missions=("bus_day", "size"),
    energy_kwh=("energyConsumption", "sum"),
)
weather_df = pd.read_csv(WEATHER_PATH, parse_dates=["date"]).set_index("date")
weather_mean = weather_df["temperature_2m_mean"]
bus_days_df["temperature_c"] = weather_mean.reindex(bus_days_df["date"]).to_numpy()
print("Busstage:", len(bus_days_df), "ohne Wetter:", int(bus_days_df["temperature_c"].isna().sum()))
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
        f"{weekend_values.mean():.2f} (Verhältnis {weekend_values.mean() / weekday_values.mean():.3f}), "
        f"q95 {weekday_values.quantile(QUANTILE):.2f} vs. {weekend_values.quantile(QUANTILE):.2f}, "
        f"Mann-Whitney p={p_value:.3g}, Rang-biseriale Korrelation={rank_biserial:.3f}"
    )
weekend_days_df = bus_days_df[is_weekend]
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
# Je Bus-Tag kann auch die Fahrtenzahl die Energie treiben: Temperatureffekt je Fahrt
pearson_missions = stats.pearsonr(temperature, bus_days_df["n_missions"])
print(f"Korrelation Fahrten je Busstag ~ Temperatur: Pearson r={pearson_missions[0]:.3f}")
energy_per_mission = energy / bus_days_df["n_missions"]
pearson_per_mission = stats.pearsonr(temperature, energy_per_mission)
print(f"Korrelation Energie je Fahrt ~ Temperatur: Pearson r={pearson_per_mission[0]:.3f}")

# einfacher Fit Energie ~ Temperatur (linear und quadratisch), Residuen je Monat/Wochentag
for degree in (1, 2):
    coefficients = np.polyfit(temperature, energy, degree)
    fitted = np.polyval(coefficients, temperature)
    residual = energy - fitted
    r_squared = 1 - residual.var() / energy.var()
    print(f"\nFit Energie ~ Temperatur (Grad {degree}): R²={r_squared:.3f}")
    residual_by_month = residual.groupby(bus_days_df["month"]).agg(["mean", "std", "count"])
    h_month = kruskal_with_effect(residual, bus_days_df["month"])
    h_weekday = kruskal_with_effect(residual, bus_days_df["weekday"])
    print(
        f"  Residuen ~ Monat: H={h_month[0]:.1f}, p={h_month[1]:.3g}, eta²_H={h_month[2]:.3f} | "
        f"Residuen ~ Wochentag: H={h_weekday[0]:.1f}, p={h_weekday[1]:.3g}, eta²_H={h_weekday[2]:.3f}"
    )
    if degree == 1:
        print("  Mittleres Residuum je Monat [kWh]:")
        print(residual_by_month.round(2).T.to_string())
        residual_by_weekday = residual.groupby(bus_days_df["weekday"]).mean()
        residual_by_weekday.index = WEEKDAY_NAMES
        print("  Mittleres Residuum je Wochentag [kWh]:")
        print(residual_by_weekday.round(2).to_string())

# Anteil erklärter Varianz: Temperatur allein vs. + Wochentag vs. + Monat (OLS mit Dummys)
def explained_variance(design: pd.DataFrame) -> float:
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
targets = prepared_df[TARGET_COLUMN_NAME]
model = train_mission_model(features, targets, dist=Gamma)
order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
# Busstag-IDs sind nach groupby sortiert; hier alle Busstage (auch ohne Wetter) verwenden
all_bus_days_df = missions_df.groupby("bus_day").agg(
    weekday=("weekday", "first"),
    month=("month", "first"),
    n_missions=("bus_day", "size"),
)
feature_values = features.to_numpy()[order]
mission_counts = all_bus_days_df["n_missions"].to_numpy()
bus_day_weekday = all_bus_days_df["weekday"].to_numpy()
bus_day_month = all_bus_days_df["month"].to_numpy()
print(f"\nModell trainiert, Laufzeit bisher {time.time() - start_time:.0f} s")

# %% B1: Bootstrap-Varianten
summary_rows = []
for year in REFERENCE_YEARS:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    daily_temperature_c = weather_mean.reindex(dates).to_numpy()
    for variant_name, variant_settings in VARIANTS.items():
        settings = dict(variant_settings)
        constant_temperature = None
        if settings.pop("use_annual_mean_temperature", False):
            constant_temperature = float(daily_temperature_c.mean())
        rng = np.random.default_rng(SEED)  # gleicher Seed je Variante
        bootstrap = bootstrap_daily_energy(
            model,
            feature_values,
            mission_counts,
            bus_day_weekday,
            bus_day_month,
            dates,
            daily_temperature_c,
            rng,
            N_SAMPLES,
            temperature_override_c=constant_temperature,
            min_pool=MIN_POOL,
            **settings,
        )
        samples = bootstrap.daily_samples
        result_df = pd.DataFrame(
            {
                "date": dates.strftime("%Y-%m-%d"),
                "energy_mean_kwh": samples.mean(axis=1),
                "energy_q50_kwh": np.quantile(samples, 0.5, axis=1),
                "energy_q90_kwh": np.quantile(samples, 0.9, axis=1),
                "energy_q95_kwh": np.quantile(samples, QUANTILE, axis=1),
                "energy_q100_kwh": samples.max(axis=1),
            }
        )
        result_df["demand_kwh"] = result_df["energy_q95_kwh"]
        result_df.to_csv(DATASET_DIR / f"analysis_bootstrap_{variant_name}_{year}.csv", index=False)
        summary_rows.append(
            {
                "year": year,
                "variant": variant_name,
                "mean_energy_kwh": result_df["energy_mean_kwh"].mean(),
                "mean_q95_kwh": result_df["energy_q95_kwh"].mean(),
                "max_q95_kwh": result_df["energy_q95_kwh"].max(),
                "fallback_dates": bootstrap.fallback_dates,
            }
        )
        print(f"{year} {variant_name}: fertig ({time.time() - start_time:.0f} s)")

summary_df = pd.DataFrame(summary_rows).set_index(["year", "variant"])
current_df = summary_df.xs("current", level="variant")
for column in ("mean_energy_kwh", "mean_q95_kwh", "max_q95_kwh"):
    summary_df[f"{column}_vs_current_%"] = [
        100 * (value / current_df.loc[year, column] - 1)
        for (year, _), value in summary_df[column].items()
    ]
print("\n=== B: Bootstrap-Varianten (N=500 Designziehungen je Datum, Seed 42) ===")
print(summary_df.round(2).to_string())
print(
    "\nMIN_POOL-Fallback (Daten mit Pool < 10 Busstagen) je Jahr, Variante current:",
    summary_df.xs("current", level="variant")["fallback_dates"].to_dict(),
)

# %% B2: Seed-Replikate (Seed-Rauschen vs. Variantenunterschied)
# Je Variante und Seed ein eigener Bootstrap für REPLICATE_YEAR; die Auswertung (mittel +- Std
# über Seeds, Entscheidung > 2 Std) erfolgt in apps/power-optimization/analysis_influence_power.py.
dates = pd.date_range(f"{REPLICATE_YEAR}-01-01", f"{REPLICATE_YEAR}-12-31", freq="D")
daily_temperature_c = weather_mean.reindex(dates).to_numpy()
replicate_rows = []
for variant_name, variant_settings in VARIANTS.items():
    for seed in REPLICATE_SEEDS:
        settings = dict(variant_settings)
        constant_temperature = None
        if settings.pop("use_annual_mean_temperature", False):
            constant_temperature = float(daily_temperature_c.mean())
        bootstrap = bootstrap_daily_energy(
            model,
            feature_values,
            mission_counts,
            bus_day_weekday,
            bus_day_month,
            dates,
            daily_temperature_c,
            np.random.default_rng(seed),
            N_SAMPLES,
            temperature_override_c=constant_temperature,
            min_pool=MIN_POOL,
            **settings,
        )
        q95 = np.quantile(bootstrap.daily_samples, QUANTILE, axis=1)
        pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "energy_q95_kwh": q95}).to_csv(
            DATASET_DIR / f"analysis_seed_{variant_name}_{REPLICATE_YEAR}_seed{seed}.csv",
            index=False,
        )
        replicate_rows.append(
            {
                "variant": variant_name,
                "seed": seed,
                "mean_energy_kwh": bootstrap.daily_samples.mean(),
                "mean_q95_kwh": q95.mean(),
                "max_q95_kwh": q95.max(),
            }
        )
        print(f"B2 {variant_name} seed {seed}: fertig ({time.time() - start_time:.0f} s)")
replicate_df = pd.DataFrame(replicate_rows)
print(f"\n=== B2: Seed-Replikate {REPLICATE_YEAR} (mittel +- Std über {len(REPLICATE_SEEDS)} Seeds) ===")
print(
    replicate_df.groupby("variant", sort=False)[["mean_energy_kwh", "mean_q95_kwh", "max_q95_kwh"]]
    .agg(["mean", "std"])
    .round(2)
    .to_string()
)

print(f"\nGesamtlaufzeit: {time.time() - start_time:.0f} s")
