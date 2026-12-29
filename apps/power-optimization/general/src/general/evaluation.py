from __future__ import annotations

import numpy as np

from general.optimization import DEFICIT_TOLERANCE_KWH, DepotParams, simulation_order


def evaluate_design(
    night_power_kw: float,
    params: DepotParams,
    eval_samples,
    n_years: int = 1000,
    rng_seed: int = 0,
    warm_up: bool = True,
) -> dict:
    samples = np.asarray(eval_samples, dtype=float)
    if samples.ndim != 2 or samples.shape[0] < 1 or samples.shape[1] < 1:
        raise ValueError("eval_samples must be 2-D (n_days, n_samples)")
    if not np.all(np.isfinite(samples)) or np.any(samples < 0):
        raise ValueError("eval_samples must be finite and >= 0")
    if n_years < 1:
        raise ValueError("n_years must be >= 1")
    if not (np.isfinite(night_power_kw) and night_power_kw >= 0):
        raise ValueError("night_power_kw must be finite and >= 0")

    number_of_days, number_of_samples = samples.shape
    charges_kwh = params.segment_charges_kwh(night_power_kw)
    segment_share_of_demand = 1.0 / params.number_of_segments
    order = simulation_order(np.median(samples, axis=1))

    random_generator = np.random.default_rng(rng_seed)
    sample_index = random_generator.integers(0, number_of_samples, size=(number_of_days, n_years))

    storage_kwh = np.zeros(n_years)
    deficit_days_per_year = np.zeros(n_years)
    unserved_kwh_per_year = np.zeros(n_years)
    max_daily_deficit_kwh = 0.0

    passes = [False, True] if warm_up else [True]
    for counted, day in ((counted, day) for counted in passes for day in order):
        daily_demand_kwh = samples[day, sample_index[day]]
        daily_deficit_kwh = np.zeros(n_years)

        for segment in range(params.number_of_segments):
            storage_after_charging_kwh = np.minimum(
                params.capacity_kwh, storage_kwh + charges_kwh[segment]
            )
            segment_demand_kwh = daily_demand_kwh * segment_share_of_demand
            daily_deficit_kwh += np.maximum(0.0, segment_demand_kwh - storage_after_charging_kwh)
            storage_kwh = np.maximum(0.0, storage_after_charging_kwh - segment_demand_kwh)

        if not counted:
            continue
        deficit_days_per_year += daily_deficit_kwh > DEFICIT_TOLERANCE_KWH
        unserved_kwh_per_year += daily_deficit_kwh
        max_daily_deficit_kwh = max(max_daily_deficit_kwh, float(daily_deficit_kwh.max()))

    return {
        "share_years_with_deficit": float(np.mean(deficit_days_per_year > 0)),
        "mean_deficit_days": float(deficit_days_per_year.mean()),
        "p95_deficit_days": float(np.percentile(deficit_days_per_year, 95)),
        "mean_unserved_kwh": float(unserved_kwh_per_year.mean()),
        "max_deficit_kwh": max_daily_deficit_kwh,
    }
