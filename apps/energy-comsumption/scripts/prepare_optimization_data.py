# Bereitet die täglichen Bedarfsprofile für apps/power-optimization auf.
# explore_weather_zurich.py ZUERST ausführen (erzeugt den Wetter-Cache), dann dieses
# Skript, danach apps/power-optimization/main.py. Schreibt
# <repo-root>/dataset/daily_demand_<year>.csv je Referenzjahr sowie
# daily_demand_eval_samples_<year>.npy (Evaluationssamples); eine veraltete
# daily_demand.csv wird entfernt.
#
# Pipeline: NGBoost-Modell (Gamma) je Fahrt (Merkmale TRAINING_COLUMNS wie in
# train_ngboost_model.py; die Geschwindigkeitsvariante aus
# train_ngboost_model_optimization.py war schlechter) -> je Tag eines Referenzjahres
# Bootstrap historischer Busstage (gleicher Wochentag, ähnliche Jahreszeit) -> jede
# gezogene Fahrt mit Zürcher Temperatur vorhersagen (Tagesmittel des Referenzdatums)
# -> je Fahrt einen Energiewert ziehen -> je Busstag summieren -> Verteilung der
# Tagesenergie. Je Datum werden N_SAMPLES + N_EVAL_SAMPLES Busstage in einem
# reproduzierbaren Bootstrap (Seed 42) gezogen: Die ersten N_SAMPLES Spalten bilden das
# DESIGNSET (Quantile q50/q90/q95/q100 -> energy_q*_kwh; demand_kwh = q95 aus Gründen
# der Abwärtskompatibilität), die übrigen N_EVAL_SAMPLES (unabhängige, i.i.d.
# Ziehungen) das EVALUATIONSSET, gespeichert als daily_demand_eval_samples_<year>.npy.
#
# q100: Das 100-%-Quantil einer Gamma-Verteilung ist unendlich; daher wird das
# empirische Maximum der N_SAMPLES Designsamples verwendet. Es ist keine physikalische
# Grenze und wächst mit N_SAMPLES (Extremwerteffekt).

# %%
import matplotlib.pyplot as plt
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
from sklearn.model_selection import train_test_split

REFERENCE_YEARS = [1996, 2010, 2022]  # kälteste, meiste Heizgradtage, wärmste
SEASON_WINDOW_MONTHS = 1  # Kandidaten-Busstage: Monat innerhalb +/- dieses Werts (zirkulär)
MIN_POOL = 10  # min. Kandidaten-Busstage, sonst nur gleicher Wochentag
N_SAMPLES = 500  # Designset: Bootstrap-Ziehungen (Busstage) je Referenzdatum
N_EVAL_SAMPLES = 500  # unabhängiges Evaluationsset je Referenzdatum
DESIGN_QUANTILES = {"q50": 0.5, "q90": 0.9, "q95": 0.95}  # q100 = empirisches Maximum
QUANTILE = 0.95  # Quantil der Tagesenergie, das als demand_kwh verwendet wird
WEEKDAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WEEKDAY_TYPE = pd.CategoricalDtype(WEEKDAY_NAMES, ordered=True)
DATASET_DIR = PATH_TO_METADATA.resolve().parent
WEATHER_PATH = DATASET_DIR / "weather_zurich_daily.csv"

# %% A: Laden
prepared_df, missions_df = load_model_data_with_dates()
missions_df["distance_km"] = missions_df["drivenDistance"] / 1000
missions_df["road_time_h"] = missions_df["roadTime"] / 3600
missions_df["temperature_c"] = missions_df["temperature_ambient_mean"] - 273.15
missions_df["weekday_name"] = pd.Categorical.from_codes(missions_df["weekday"], dtype=WEEKDAY_TYPE)

print("Number of missions:", len(missions_df))
print("Period:", missions_df["date"].min().date(), "to", missions_df["date"].max().date())

# Busstage: eine ID je (Bus, Datum); missions_df["bus_day"] indexiert bus_days_df
missions_df["bus_day"] = missions_df.groupby(["busNumber", "date"]).ngroup()
bus_days_df = missions_df.groupby("bus_day").agg(
    busNumber=("busNumber", "first"),
    date=("date", "first"),
    weekday=("weekday", "first"),
    month=("month", "first"),
    n_missions=("bus_day", "size"),
    energy_kwh=("energyConsumption", "sum"),
)
bus_days_df["weekday_name"] = pd.Categorical.from_codes(bus_days_df["weekday"], dtype=WEEKDAY_TYPE)
print("Number of bus-days:", len(bus_days_df))
print("Missions per (bus, day):")
print(bus_days_df["n_missions"].describe().round(3).to_string())

# %% B: Streuung
value_columns = ["distance_km", "road_time_h", "temperature_c"]
for group in (["weekday_name"], ["month"], ["weekday_name", "month"]):
    spread_df = missions_df.groupby(group, observed=True)[value_columns].agg(
        ["count", "mean", "std", "var"]
    )
    print(f"\nSpread per {' x '.join(group)}:")
    print(spread_df.round(3).to_string())

# Plausibilitätsprüfung: wie viele Fahrten macht ein Bus pro Tag?
per_weekday = bus_days_df.groupby("weekday_name", observed=True)["n_missions"]
missions_per_day_df = pd.concat(
    [
        per_weekday.agg(bus_days="count", mean="mean"),
        pd.crosstab(bus_days_df["weekday_name"], bus_days_df["n_missions"], normalize="index")
        .add_prefix("share_")
        .add_suffix("_missions"),
    ],
    axis=1,
)
print("\nMissions per bus-day per weekday:")
print(missions_per_day_df.round(3).to_string())

# %% C: Strecke vs. Fahrzeit
# Lineare Regression nur zur Anzeige; Ausreißer (> 3 Std. der Residuen) werden gemeldet, nicht entfernt.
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

residuals = missions_df["road_time_h"] - (
    slope * missions_df["distance_km"] + intercept
)
outliers_df = missions_df[np.abs(residuals) > 3 * residuals.std()]
print(f"Outliers beyond 3 std of residual: {len(outliers_df)}")
print(
    outliers_df[["startTime", "busNumber", "distance_km", "road_time_h"]]
    .round(3)
    .to_string()
)

# %% D: Modell je Fahrt (Gamma-NGBoost, spiegelt train_ngboost_model.py)
# Merkmale: TRAINING_COLUMNS (inkl. roadTime); die Geschwindigkeitsvariante war schlechter.
features = prepared_df[TRAINING_COLUMNS]
targets = prepared_df[TARGET_COLUMN_NAME]
features_train, features_test, targets_train, targets_test = train_test_split(
    features, targets, random_state=42
)
test_model = train_mission_model(features_train, targets_train, dist=Gamma)
test_dist = test_model.pred_dist(features_test).dist
actual = targets_test.to_numpy()
predicted = np.asarray(test_dist.mean())
print("Mission level: test MAE [kWh]:", round(float(np.mean(np.abs(actual - predicted))), 3))
print(
    f"Mission level: test coverage of {QUANTILE:.0%} quantile:",
    round(float(np.mean(actual <= test_dist.ppf(QUANTILE))), 3),
)

# Tagesebene: Summe der Testfahrten je Busstag (mittlere Vorhersage vs. Ist)
test_days = missions_df.loc[features_test.index, "bus_day"].to_numpy()
daily_test_df = (
    pd.DataFrame({"bus_day": test_days, "actual": actual, "predicted": predicted})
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
if len(complete_df):
    print(
        "Daily level (bus-days fully in test set): MAE [kWh]:",
        round(float((complete_df["actual"] - complete_df["predicted"]).abs().mean()), 3),
        f"({len(complete_df)} bus-days)",
    )

# Endmodell für den Bootstrap: trainiert auf allen Fahrten
model = train_mission_model(features, targets, dist=Gamma)

# %% E: Wetterdaten laden
if not WEATHER_PATH.exists():
    raise FileNotFoundError(
        f"{WEATHER_PATH} not found. Run apps/energy-comsumption/scripts/"
        "explore_weather_zurich.py first (downloads and caches the weather data)."
    )
weather_df = pd.read_csv(WEATHER_PATH, parse_dates=["date"]).set_index("date")
weather_mean = weather_df["temperature_2m_mean"]

# %% F: Bootstrap Referenzjahre
rng = np.random.default_rng(42)
# CSR-Layout der Fahrten je Busstag (Busstag-IDs sind sortiert, siehe groupby)
order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
bd_n = bus_days_df["n_missions"].to_numpy()
feature_values = features.to_numpy()[order]  # nach Busstag sortiert
bd_weekday = bus_days_df["weekday"].to_numpy()
bd_month = bus_days_df["month"].to_numpy()


def bootstrap_dates(dates: pd.DatetimeIndex, label: str):
    """Bootstrap der Tagesenergie für ``dates``.

    Gibt (result_df, daily_samples) zurück; daily_samples hat N_SAMPLES Designspalten,
    gefolgt von N_EVAL_SAMPLES Evaluationsspalten. result_df verwendet nur das Designset.
    """
    weather_c = weather_mean.reindex(dates).to_numpy()
    assert np.isfinite(weather_c).all(), f"missing weather data in {label}"

    n_draws = N_SAMPLES + N_EVAL_SAMPLES
    bootstrap = bootstrap_daily_energy(
        model,
        feature_values,
        bd_n,
        bd_weekday,
        bd_month,
        dates,
        weather_c,
        rng,
        n_draws,
        condition_on_weekday=True,
        month_window=SEASON_WINDOW_MONTHS,
        min_pool=MIN_POOL,
    )
    print(
        f"{label}: dates with fallback to weekday-only pool: "
        f"{bootstrap.fallback_dates} of {len(dates)}"
    )
    drawn = bootstrap.drawn_bus_days
    daily_samples = bootstrap.daily_samples
    design = daily_samples[:, :N_SAMPLES]

    result_df = pd.DataFrame({"date": dates})
    result_df["weekday"] = dates.day_of_week
    result_df["weekday_name"] = pd.Categorical.from_codes(result_df["weekday"], dtype=WEEKDAY_TYPE)
    result_df["month"] = dates.month
    result_df["temperature_c"] = weather_c
    result_df["temperature_model_c"] = bootstrap.model_temperature_c
    result_df["missions_mean"] = bd_n[drawn[:, :N_SAMPLES]].mean(axis=1)
    result_df["energy_mean_kwh"] = design.mean(axis=1)
    result_df["energy_std_kwh"] = design.std(axis=1, ddof=1)
    for name, level in DESIGN_QUANTILES.items():
        result_df[f"energy_{name}_kwh"] = np.quantile(design, level, axis=1)
    result_df["energy_q100_kwh"] = design.max(axis=1)  # empirisches Maximum, siehe Header
    result_df["demand_kwh"] = result_df["energy_q95_kwh"]
    return result_df, daily_samples


def bootstrap_year(year: int) -> tuple[pd.DataFrame, np.ndarray]:
    """Gibt (result_df, eval_samples) zurück; eval_samples hat die Form (Tage, N_EVAL_SAMPLES)."""
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    result_df, samples = bootstrap_dates(dates, str(year))
    return result_df, samples[:, N_SAMPLES:].astype(np.float32)


year_results = {}
eval_results = {}
for year in REFERENCE_YEARS:
    result_df, eval_samples = bootstrap_year(year)
    eval_results[year] = eval_samples
    expected = 366 if pd.Timestamp(year, 1, 1).is_leap_year else 365
    assert len(result_df) == expected
    assert np.isfinite(result_df["demand_kwh"]).all() and (result_df["demand_kwh"] >= 0).all()
    assert eval_samples.shape == (expected, N_EVAL_SAMPLES) and np.isfinite(eval_samples).all()
    year_results[year] = result_df

# %% F2: Validierung gegen die historischen Busstage
# Plausibilitätslauf auf den historischen Daten (gleiche Tage wie die Daten, Zürcher
# Tagesmitteltemperatur); geprüft wird die Kette Bootstrap/Modell. Verglichen
# je Wochentag: Mittel und 95-%-Quantil der Tagesenergie je Busstag.
hist_dates = pd.DatetimeIndex(sorted(bus_days_df["date"].unique()))
hist_dates = hist_dates[hist_dates.isin(weather_mean.index)]
hist_result_df, hist_samples = bootstrap_dates(hist_dates, "historical dates")
hist_weekday = hist_result_df["weekday"].to_numpy()
rows = {}
for weekday, name in enumerate(WEEKDAY_NAMES):
    actual_day = bus_days_df.loc[bus_days_df["weekday"] == weekday, "energy_kwh"]
    sampled = hist_samples[hist_weekday == weekday].ravel()
    rows[name] = {
        "hist_mean": actual_day.mean(),
        "boot_mean": sampled.mean(),
        "hist_q95": actual_day.quantile(QUANTILE),
        "boot_q95": np.quantile(sampled, QUANTILE),
        "hist_missions": bus_days_df.loc[bus_days_df["weekday"] == weekday, "n_missions"].mean(),
        "boot_missions": hist_result_df.loc[hist_weekday == weekday, "missions_mean"].mean(),
    }
rows["alle"] = {
    "hist_mean": bus_days_df["energy_kwh"].mean(),
    "boot_mean": hist_samples.mean(),
    "hist_q95": bus_days_df["energy_kwh"].quantile(QUANTILE),
    "boot_q95": np.quantile(hist_samples, QUANTILE),
    "hist_missions": bus_days_df["n_missions"].mean(),
    "boot_missions": hist_result_df["missions_mean"].mean(),
}
print("\nValidation (historical dates): historical bus-days vs. bootstrap [kWh]:")
print(pd.DataFrame(rows).T.round(1).to_string())
print(
    "Mean of per-date q95 (= mean demand_kwh on historical dates):",
    round(float(hist_result_df["demand_kwh"].mean()), 1),
)
print(
    "Mean energy_mean_kwh per reference year:",
    {year: round(float(df["energy_mean_kwh"].mean()), 1) for year, df in year_results.items()},
)

# %% G: Zusammenfassung und Export
summary_df = pd.DataFrame(
    {
        year: {
            "days": len(df),
            "mean_energy_kwh": df["energy_mean_kwh"].mean(),
            "mean_demand_kwh": df["demand_kwh"].mean(),
            "max_demand_kwh": df["demand_kwh"].max(),
            "mean_missions_per_day": df["missions_mean"].mean(),
            "temp_mean_c": df["temperature_c"].mean(),
            "temp_min_c": df["temperature_c"].min(),
            "temp_max_c": df["temperature_c"].max(),
        }
        for year, df in year_results.items()
    }
).T
print(summary_df.round(2).to_string())

# veraltete Ausgabe der früheren Ein-Jahres-Version
stale_path = DATASET_DIR / "daily_demand.csv"
if stale_path.exists():
    stale_path.unlink()
    print("Removed stale", stale_path)

for year, df in year_results.items():
    output_path = DATASET_DIR / f"daily_demand_{year}.csv"
    export_df = df.copy()
    export_df["date"] = export_df["date"].dt.strftime("%Y-%m-%d")
    export_df.to_csv(output_path, index=False)
    print("Wrote", output_path)
    eval_path = DATASET_DIR / f"daily_demand_eval_samples_{year}.npy"
    np.save(eval_path, eval_results[year])
    print("Wrote", eval_path, eval_results[year].shape)

fig, ax = plt.subplots(figsize=(12, 5))
for year, df in year_results.items():
    ax.plot(df["date"].dt.day_of_year, df["demand_kwh"], label=str(year), lw=0.8)
ax.set(xlabel="Day of year", ylabel="Demand [kWh/day]", title="Daily demand per reference year")
ax.legend()
plt.tight_layout()
plt.show()
