from __future__ import annotations

import numpy as np

from general.optimization import DepotParams

POWER_TOLERANCE_KW = 1e-6
DEFICIT_TOLERANCE_KWH = 1e-9


def draw_random_years(candidates, n_years: int, rng_seed: int) -> np.ndarray:
    if len(candidates) < 1 or any(np.size(values) < 1 for values in candidates):
        raise ValueError("every day needs at least one candidate")
    if n_years < 1:
        raise ValueError("n_years must be >= 1")
    rng = np.random.default_rng(rng_seed)
    position = rng.random((len(candidates), n_years))
    demand = np.empty_like(position)
    for day, values in enumerate(candidates):
        values = np.asarray(values, dtype=float)
        demand[day] = values[(position[day] * values.size).astype(int)]
    if not np.all(np.isfinite(demand)) or np.any(demand < 0):
        raise ValueError("candidates must be finite and >= 0")
    return demand


def _years_with_deficit(demand_in_order, night_power_kw, params: DepotParams) -> np.ndarray:
    n_years = demand_in_order.shape[1]
    night_charge_kwh = night_power_kw * params.night_hours
    intermediate_kwh = params.intermediate_power_kw * params.intermediate_hours
    charges_kwh = [night_charge_kwh] + [intermediate_kwh] * (params.number_of_segments - 1)
    storage_kwh = np.zeros(n_years)
    max_deficit_kwh = np.full(n_years, -np.inf)
    for daily_demand_kwh in demand_in_order:
        segment_demand_kwh = daily_demand_kwh / params.number_of_segments
        for charge_kwh in charges_kwh:
            balance_kwh = (
                np.minimum(params.capacity_kwh, storage_kwh + charge_kwh) - segment_demand_kwh
            )
            np.maximum(max_deficit_kwh, -balance_kwh, out=max_deficit_kwh)
            storage_kwh = np.maximum(0.0, balance_kwh)
    return max_deficit_kwh > DEFICIT_TOLERANCE_KWH


def optimize_random_years(demand_kwh, params: DepotParams) -> np.ndarray:
    demand = np.asarray(demand_kwh, dtype=float)
    if demand.ndim != 2 or demand.shape[0] < 1 or demand.shape[1] < 1:
        raise ValueError("demand_kwh must be 2-D (n_days, n_years)")
    n_days, n_years = demand.shape
    order = (np.arange(n_days)[:, None] + demand.argmin(axis=0)) % n_days
    demand = np.take_along_axis(demand, order, axis=0)

    upper_limit_kw = params.capacity_kwh / params.night_hours
    lower_kw = np.zeros(n_years)
    upper_kw = np.full(n_years, upper_limit_kw)
    infeasible = _years_with_deficit(demand, upper_kw, params)
    if not infeasible.all():
        width_kw = upper_limit_kw
        while width_kw > POWER_TOLERANCE_KW:
            middle_kw = 0.5 * (lower_kw + upper_kw)
            deficit = _years_with_deficit(demand, middle_kw, params)
            lower_kw = np.where(deficit, middle_kw, lower_kw)
            upper_kw = np.where(deficit, upper_kw, middle_kw)
            width_kw *= 0.5
    return np.where(infeasible, np.inf, upper_kw)


def median_power(powers_kw) -> float:
    powers = np.sort(np.asarray(powers_kw, dtype=float))
    return float(powers[powers.size // 2])
