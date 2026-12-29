import numpy as np
import pandas as pd
from energy_consumption.datasets import TARGET_COLUMN_NAME, TRAINING_COLUMNS
from energy_consumption.optimization_data import (
    DATASET_DIR,
    add_bus_days,
    bootstrap_daily_energy,
    candidate_daily_energy,
    load_model_data_with_dates,
    load_zurich_daily_weather,
    train_mission_model,
)

REFERENCE_YEARS = [1996, 2010, 2022]
N_SAMPLES = 500
N_EVAL_SAMPLES = 500
SEED = 42
MISSION_QUANTILES = {
    "energy_q50_kwh": 0.5,
    "energy_q90_kwh": 0.9,
    "energy_q95_kwh": 0.95,
}

prepared_df, missions_df = load_model_data_with_dates()
bus_days_df = add_bus_days(missions_df)
model = train_mission_model(prepared_df[TRAINING_COLUMNS], prepared_df[TARGET_COLUMN_NAME])
weather_mean_c = load_zurich_daily_weather()["temperature_2m_mean"]
mission_order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
feature_values = prepared_df[TRAINING_COLUMNS].to_numpy()[mission_order]

rng = np.random.default_rng(SEED)
for year in REFERENCE_YEARS:
    dates = pd.date_range(f"{year}-01-01", f"{year}-12-31", freq="D")
    temperature_c = weather_mean_c.reindex(dates).to_numpy()
    candidates_df = candidate_daily_energy(
        model, feature_values, bus_days_df, dates, temperature_c, MISSION_QUANTILES
    )
    mean_temperature_df = candidate_daily_energy(
        model,
        feature_values,
        bus_days_df,
        dates,
        np.full(len(dates), temperature_c.mean()),
        {"energy_q95_mean_temperature_kwh": 0.95},
    )
    candidates_df = candidates_df.merge(mean_temperature_df, on=["date", "bus_day"])
    candidates_df.to_csv(DATASET_DIR / f"bus_day_demand_{year}.csv", index=False)

    daily_samples = bootstrap_daily_energy(
        model,
        feature_values,
        bus_days_df,
        dates,
        temperature_c,
        rng,
        N_SAMPLES + N_EVAL_SAMPLES,
    )
    pd.DataFrame(
        {
            "date": dates.strftime("%Y-%m-%d"),
            "energy_mean_kwh": daily_samples[:, :N_SAMPLES].mean(axis=1),
        }
    ).to_csv(DATASET_DIR / f"daily_demand_{year}.csv", index=False)
    np.save(
        DATASET_DIR / f"daily_demand_eval_samples_{year}.npy",
        daily_samples[:, N_SAMPLES:].astype(np.float32),
    )
    print(f"{year}: written")
