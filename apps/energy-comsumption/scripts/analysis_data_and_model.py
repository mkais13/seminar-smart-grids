# Übersicht über Daten und Modell (nur zum Verständnis, die Pipeline braucht dieses Skript nicht).
#
# Reihenfolge: prepare_optimization_data.py zuerst ausführen (Teil G liest dessen Ausgabe).
#
# ERGEBNIS (Messwerte aus einem Lauf, ca. 40 s)
#
# Daten (Teile A-C): 1409 Fahrten, 1129 Busstage (Bus x Datum), Zeitraum 2019-04-30 bis
#   2022-12-10; im Mittel 1.25 Fahrten je Busstag (max. 3). Je Wochentag 68 (So) bis 190 (Di)
#   Busstage. Das Wochenende fährt weiter je Fahrt: mittlere Strecke Sa 179 km, So 228 km gegen
#   130-148 km an Werktagen (Fahrzeit entsprechend 11.4 / 14.5 h gegen 8.4-9.7 h). Strecke und
#   Fahrzeit sind fast kollinear (r = 0.993, 25 Ausreißer jenseits 3 Std. der Residuen).
#
# Modell (Teil D1, Gamma-NGBoost, Merkmale TRAINING_COLUMNS, Testsplit 25 %):
#   Fahrt: MAE 17.0 kWh, 95-%-Quantil deckt 95.2 % der Testfahrten ab.
#   Busstag (Summe der Testfahrten): MAE 17.6 kWh bei 246 kWh Mittel (334 Busstage); nur
#   vollständig im Test liegende Busstage (225): MAE 21.9 kWh.
#
# Geschwindigkeitsvariante (Teil D2, roadTime durch speed_kmh ersetzt, gleicher Split,
#   konforme 95-%-Abdeckung): schlechter. MAE 17.68 gegen 16.04 kWh, NLL 4.54 gegen 4.38,
#   Abdeckung 0.924 gegen 0.963. Deshalb bleibt TRAINING_COLUMNS im Einsatz; die Variante
#   (add_speed_feature, train_ngboost_model_optimization.py) wurde entfernt.
#
# Validierung des Bootstraps (Teil F, 500 Ziehungen je historischem Datum): Der Bootstrap
#   liegt über der Historie, also konservativ. Alle Wochentage: Mittel 316 gegen 297 kWh
#   (+6 %), q95 574 gegen 507 kWh (+13 %); Fahrten je Busstag stimmen (1.2 gegen 1.2).
#   Grund: Die Historie ist eine einzelne Realisierung, der Bootstrap zieht zusätzlich je
#   Fahrt aus der Vorhersageverteilung (zusätzliche Streuung). Größte Abweichung am Sonntag
#   (q95 664 gegen 593 kWh), kleinste am Samstag (599 gegen 587 kWh).
#
# Bedarfsprofile (Teil G): mittleres q95 564 / 562 / 543 kWh je Tag in 1996 / 2010 / 2022,
#   Maximum der Tages-q95 743 / 772 / 755 kWh (Mitteltemperatur 8.8 / 9.0 / 11.2 Grad C).

# %%
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.metadata import (
    ROAD_TIME_COLUMN_NAME,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
)
from energy_consumption.optimization_data import (
    DATASET_DIR,
    add_bus_days,
    bootstrap_daily_energy,
    load_model_data_with_dates,
    load_zurich_daily_weather,
    train_mission_model,
)
from sklearn.model_selection import train_test_split

REFERENCE_YEARS = [1996, 2010, 2022]
QUANTILE = 0.95
N_VALIDATION_DRAWS = 500  # Bootstrap-Ziehungen je Datum in der Validierung (Teil F)
WEEKDAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WEEKDAY_TYPE = pd.CategoricalDtype(WEEKDAY_NAMES, ordered=True)

# %% A: Laden
prepared_df, missions_df = load_model_data_with_dates()
missions_df["distance_km"] = missions_df["drivenDistance"] / 1000
missions_df["road_time_h"] = missions_df["roadTime"] / 3600
missions_df["temperature_c"] = missions_df["temperature_ambient_mean"] - 273.15
missions_df["weekday_name"] = pd.Categorical.from_codes(missions_df["weekday"], dtype=WEEKDAY_TYPE)
bus_days_df = add_bus_days(missions_df)
bus_days_df["weekday_name"] = pd.Categorical.from_codes(bus_days_df["weekday"], dtype=WEEKDAY_TYPE)

print("Number of missions:", len(missions_df))
print("Period:", missions_df["date"].min().date(), "to", missions_df["date"].max().date())
print("Number of bus-days:", len(bus_days_df))
print("Missions per bus-day:")
print(bus_days_df["n_missions"].describe().round(3).to_string())

# %% B: Streuung von Strecke, Fahrzeit und Temperatur je Wochentag und Monat
value_columns = ["distance_km", "road_time_h", "temperature_c"]
for group in (["weekday_name"], ["month"], ["weekday_name", "month"]):
    spread_df = missions_df.groupby(group, observed=True)[value_columns].agg(
        ["count", "mean", "std", "var"]
    )
    print(f"\nSpread per {' x '.join(group)}:")
    print(spread_df.round(3).to_string())

# Plausibilitätsprüfung: wie viele Fahrten macht ein Bus pro Tag?
missions_per_weekday = bus_days_df.groupby("weekday_name", observed=True)["n_missions"]
missions_per_day_df = pd.concat(
    [
        missions_per_weekday.agg(bus_days="count", mean="mean"),
        pd.crosstab(bus_days_df["weekday_name"], bus_days_df["n_missions"], normalize="index")
        .add_prefix("share_")
        .add_suffix("_missions"),
    ],
    axis=1,
)
print("\nMissions per bus-day per weekday:")
print(missions_per_day_df.round(3).to_string())

# %% C: Strecke vs. Fahrzeit
# Lineare Regression nur zur Anzeige; Ausreißer (> 3 Std. der Residuen) werden gemeldet.
fig, ax = plt.subplots(figsize=(8, 6))
for index, name in enumerate(WEEKDAY_NAMES):
    subset = missions_df[missions_df["weekday_name"] == name]
    ax.scatter(
        subset["distance_km"],
        subset["road_time_h"],
        color=plt.get_cmap("tab10")(index),
        s=10,
        alpha=0.6,
        label=name,
    )
slope, intercept = np.polyfit(missions_df["distance_km"], missions_df["road_time_h"], 1)
x_line = np.array([missions_df["distance_km"].min(), missions_df["distance_km"].max()])
ax.plot(x_line, slope * x_line + intercept, "k--", label="Regression")
ax.set(xlabel="Distance [km]", ylabel="Road time [h]", title="Distance vs. road time")
ax.legend()
plt.tight_layout()
plt.show()

residuals = missions_df["road_time_h"] - (slope * missions_df["distance_km"] + intercept)
print(f"Outliers beyond 3 std of residual: {int((np.abs(residuals) > 3 * residuals.std()).sum())}")
correlation = missions_df["distance_km"].corr(missions_df["road_time_h"])
print("Correlation distance vs. road time:", round(correlation, 3))

# %% D1: Modellgüte auf dem Testsplit (Gamma-NGBoost, Merkmale TRAINING_COLUMNS)
features = prepared_df[TRAINING_COLUMNS]
targets = prepared_df[TARGET_COLUMN_NAME]
features_train, features_test, targets_train, targets_test = train_test_split(
    features, targets, random_state=42
)
test_model = train_mission_model(features_train, targets_train)
test_dist = test_model.pred_dist(features_test).dist
actual = targets_test.to_numpy()
predicted = np.asarray(test_dist.mean())
print("Mission level: test MAE [kWh]:", round(float(np.mean(np.abs(actual - predicted))), 3))
print(
    f"Mission level: test coverage of {QUANTILE:.0%} quantile:",
    round(float(np.mean(actual <= test_dist.ppf(QUANTILE))), 3),
)

# Tagesebene: Summe der Testfahrten je Busstag (mittlere Vorhersage vs. Ist)
daily_test_df = (
    pd.DataFrame(
        {
            "bus_day": missions_df.loc[features_test.index, "bus_day"].to_numpy(),
            "actual": actual,
            "predicted": predicted,
        }
    )
    .groupby("bus_day")
    .agg(actual=("actual", "sum"), predicted=("predicted", "sum"), n_test=("actual", "size"))
)
daily_test_df["n_all"] = bus_days_df.loc[daily_test_df.index, "n_missions"]
complete_df = daily_test_df[daily_test_df["n_test"] == daily_test_df["n_all"]]
print(
    "Daily level (sum of test missions per bus-day): MAE [kWh]:",
    round(float((daily_test_df["actual"] - daily_test_df["predicted"]).abs().mean()), 3),
    f"({len(daily_test_df)} bus-days, mean actual {daily_test_df['actual'].mean():.1f} kWh)",
)
print(
    "Daily level (bus-days fully in test set): MAE [kWh]:",
    round(float((complete_df["actual"] - complete_df["predicted"]).abs().mean()), 3),
    f"({len(complete_df)} bus-days)",
)

# %% D2: Geschwindigkeitsvariante (roadTime durch speed_kmh ersetzt) gegen TRAINING_COLUMNS
# Gleicher Split wie oben, Trainingsdaten noch einmal in Fit (75 %) und Kalibrierung (25 %)
# geteilt; Abdeckung des 95-%-Intervalls mit konformer Korrektur auf der Kalibrierung.
prepared_with_speed_df = prepared_df.assign(
    speed_kmh=prepared_df["drivenDistance"] / 1000 / (prepared_df[ROAD_TIME_COLUMN_NAME] / 3600)
)
speed_columns = [c for c in TRAINING_COLUMNS if c != ROAD_TIME_COLUMN_NAME] + ["speed_kmh"]


def compare_feature_set(columns: list[str]) -> dict:
    """MAE, NLL und konforme 95-%-Abdeckung (Test) für ein Merkmalset."""
    x_train, x_test, y_train, y_test = train_test_split(
        prepared_with_speed_df[columns], targets, random_state=42
    )
    x_fit, x_cal, y_fit, y_cal = train_test_split(x_train, y_train, test_size=0.25, random_state=42)
    model = train_mission_model(x_fit, y_fit)
    test_dist = model.pred_dist(x_test).dist
    cal_dist = model.pred_dist(x_cal).dist
    y_actual, y_calibration = y_test.to_numpy(), y_cal.to_numpy()
    # Abstand jedes Kalibrierwerts zum 95-%-Intervall, daraus die konforme Aufweitung
    scores = np.maximum.reduce(
        (
            cal_dist.ppf(0.025) - y_calibration,
            y_calibration - cal_dist.ppf(0.975),
            np.zeros_like(y_calibration),
        )
    )
    rank = int(np.ceil((len(scores) + 1) * 0.95))
    adjustment = np.sort(np.append(scores, np.inf))[rank - 1]
    lower = np.maximum(0, test_dist.ppf(0.025) - adjustment)
    upper = test_dist.ppf(0.975) + adjustment
    return {
        "MAE (kWh)": np.mean(np.abs(y_actual - np.asarray(test_dist.mean()))),
        "NLL": -np.mean(test_dist.logpdf(y_actual)),
        "95% coverage (conformal)": np.mean((y_actual >= lower) & (y_actual <= upper)),
    }


feature_set_comparison = {
    "TRAINING_COLUMNS (roadTime)": compare_feature_set(TRAINING_COLUMNS),
    "speed variant (speed_kmh)": compare_feature_set(speed_columns),
}
print("\nGamma: feature sets (same split):")
print(pd.DataFrame(feature_set_comparison).T.round(3).to_string())

# %% F: Validierung des Bootstraps gegen die historischen Busstage
# Bootstrap für genau die historischen Daten (Zürcher Tagesmitteltemperatur), verglichen
# je Wochentag: Mittel und 95-%-Quantil der Tagesenergie je Busstag sowie Fahrten je Busstag.
final_model = train_mission_model(features, targets)
weather_mean_c = load_zurich_daily_weather()["temperature_2m_mean"]
mission_order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
historical_dates = pd.DatetimeIndex(sorted(bus_days_df["date"].unique()))
historical_dates = historical_dates[historical_dates.isin(weather_mean_c.index)]
bootstrap = bootstrap_daily_energy(
    final_model,
    features.to_numpy()[mission_order],
    bus_days_df["n_missions"].to_numpy(),
    bus_days_df["weekday"].to_numpy(),
    bus_days_df["month"].to_numpy(),
    historical_dates,
    weather_mean_c.reindex(historical_dates).to_numpy(),
    np.random.default_rng(42),
    N_VALIDATION_DRAWS,
)
sampled_weekday = historical_dates.day_of_week.to_numpy()
sampled_missions = bus_days_df["n_missions"].to_numpy()[bootstrap.drawn_bus_days].mean(axis=1)


def compare_with_history(history_df: pd.DataFrame, is_sampled: np.ndarray) -> dict:
    """Historische Busstage (``history_df``) gegen die Bootstrap-Tage ``is_sampled``."""
    sampled = bootstrap.daily_samples[is_sampled].ravel()
    return {
        "hist_mean": history_df["energy_kwh"].mean(),
        "boot_mean": sampled.mean(),
        "hist_q95": history_df["energy_kwh"].quantile(QUANTILE),
        "boot_q95": np.quantile(sampled, QUANTILE),
        "hist_missions": history_df["n_missions"].mean(),
        "boot_missions": sampled_missions[is_sampled].mean(),
    }


validation = {
    name: compare_with_history(
        bus_days_df[bus_days_df["weekday"] == weekday], sampled_weekday == weekday
    )
    for weekday, name in enumerate(WEEKDAY_NAMES)
}
validation["alle"] = compare_with_history(bus_days_df, np.ones(len(historical_dates), dtype=bool))
print("\nValidation (historical dates): historical bus-days vs. bootstrap [kWh]:")
print(pd.DataFrame(validation).T.round(1).to_string())

# %% G: Bedarfsprofile der Referenzjahre (Ausgabe von prepare_optimization_data.py)
fig, ax = plt.subplots(figsize=(12, 5))
for year in REFERENCE_YEARS:
    demand_df = pd.read_csv(DATASET_DIR / f"daily_demand_{year}.csv", parse_dates=["date"])
    ax.plot(demand_df["date"].dt.day_of_year, demand_df["energy_q95_kwh"], label=str(year), lw=0.8)
    print(
        f"{year}: Tage {len(demand_df)}, mittleres q95 {demand_df['energy_q95_kwh'].mean():.1f} kWh, "
        f"max q95 {demand_df['energy_q95_kwh'].max():.1f} kWh, "
        f"Temperatur {demand_df['temperature_c'].mean():.1f} C"
    )
ax.set(xlabel="Day of year", ylabel="q95 demand [kWh/day]", title="Daily demand per reference year")
ax.legend()
plt.tight_layout()
plt.show()
