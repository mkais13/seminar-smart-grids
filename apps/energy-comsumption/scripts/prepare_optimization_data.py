# Bereitet die täglichen Bedarfsprofile für apps/power-optimization auf (danach main.py dort).
#
# Pipeline: NGBoost-Modell (Gamma) je Fahrt, trainiert auf allen Fahrten (Merkmale
# TRAINING_COLUMNS wie in train_ngboost_model.py) -> je Tag eines Referenzjahres Bootstrap
# historischer Busstage (gleicher Wochentag, ähnliche Jahreszeit) -> jede gezogene Fahrt mit
# der Zürcher Tagesmitteltemperatur des Referenzdatums vorhersagen -> je Fahrt einen
# Energiewert ziehen -> je Busstag summieren -> Verteilung der Tagesenergie.
#
# Je Datum werden N_SAMPLES + N_EVAL_SAMPLES Busstage in einem reproduzierbaren Bootstrap
# (Seed 42) gezogen. Die ersten N_SAMPLES bilden das DESIGNSET (Quantile q50/q90/q95/q100,
# Spalten energy_q*_kwh), die übrigen N_EVAL_SAMPLES das unabhängige EVALUATIONSSET.
#
# q100: Das 100-%-Quantil einer Gamma-Verteilung ist unendlich; daher wird das empirische
# Maximum der N_SAMPLES Designsamples verwendet. Es ist keine physikalische Grenze und
# wächst mit N_SAMPLES (Extremwerteffekt).
#
# Schreibt nach <repo-root>/dataset/:
#   daily_demand_<year>.csv               date, weekday, month, temperature_c, energy_q*_kwh
#   daily_demand_eval_samples_<year>.npy  Form (Tage, N_EVAL_SAMPLES), float32
# Das Wetter (weather_zurich_daily.csv) wird bei Bedarf heruntergeladen.

# %%
import numpy as np
import pandas as pd
from energy_consumption.datasets import TARGET_COLUMN_NAME, TRAINING_COLUMNS
from energy_consumption.optimization_data import (
    DATASET_DIR,
    add_bus_days,
    bootstrap_daily_energy,
    load_model_data_with_dates,
    load_zurich_daily_weather,
    train_mission_model,
)

REFERENCE_YEARS = [1996, 2010, 2022]  # kältestes Jahr, meiste Eistage, wärmstes Jahr
SEASON_WINDOW_MONTHS = 1  # Kandidaten-Busstage: Monat innerhalb +/- dieses Werts (zirkulär)
MIN_POOL = 10  # min. Kandidaten-Busstage, sonst nur gleicher Wochentag
N_SAMPLES = 500  # Designset: Bootstrap-Ziehungen (Busstage) je Referenzdatum
N_EVAL_SAMPLES = 500  # unabhängiges Evaluationsset je Referenzdatum
DESIGN_QUANTILES = {"q50": 0.5, "q90": 0.9, "q95": 0.95}  # q100 = empirisches Maximum
SEED = 42

# %% Daten laden, Modell auf allen Fahrten trainieren
prepared_df, missions_df = load_model_data_with_dates()
bus_days_df = add_bus_days(missions_df)
model = train_mission_model(prepared_df[TRAINING_COLUMNS], prepared_df[TARGET_COLUMN_NAME])
weather_mean_c = load_zurich_daily_weather()["temperature_2m_mean"]

# Fahrtmerkmale nach Busstag sortiert (Layout, das bootstrap_daily_energy erwartet)
mission_order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
feature_values = prepared_df[TRAINING_COLUMNS].to_numpy()[mission_order]

# %% Bootstrap je Referenzjahr und Export
rng = np.random.default_rng(SEED)
for year in REFERENCE_YEARS:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    temperature_c = weather_mean_c.reindex(dates).to_numpy()
    bootstrap = bootstrap_daily_energy(
        model,
        feature_values,
        bus_days_df["n_missions"].to_numpy(),
        bus_days_df["weekday"].to_numpy(),
        bus_days_df["month"].to_numpy(),
        dates,
        temperature_c,
        rng,
        N_SAMPLES + N_EVAL_SAMPLES,
        condition_on_weekday=True,
        month_window=SEASON_WINDOW_MONTHS,
        min_pool=MIN_POOL,
    )
    print(f"{year}: Daten mit Fallback auf Wochentag-Pool: {bootstrap.fallback_dates} von {len(dates)}")
    design_samples = bootstrap.daily_samples[:, :N_SAMPLES]
    eval_samples = bootstrap.daily_samples[:, N_SAMPLES:].astype(np.float32)

    demand_df = pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "weekday": dates.day_of_week,
            "month": dates.month,
            "temperature_c": temperature_c,
        }
    )
    for name, level in DESIGN_QUANTILES.items():
        demand_df[f"energy_{name}_kwh"] = np.quantile(design_samples, level, axis=1)
    demand_df["energy_q100_kwh"] = design_samples.max(axis=1)  # empirisches Maximum

    demand_df.to_csv(DATASET_DIR / f"daily_demand_{year}.csv", index=False)
    np.save(DATASET_DIR / f"daily_demand_eval_samples_{year}.npy", eval_samples)
    print(f"{year}: geschrieben, mittleres q95 = {demand_df['energy_q95_kwh'].mean():.1f} kWh/Tag")
