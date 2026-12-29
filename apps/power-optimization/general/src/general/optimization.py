from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOURS_PER_DAY = 24
DEFICIT_TOLERANCE_KWH = 1e-9
MAX_BISECTION_STEPS = 200


@dataclass(frozen=True)
class DepotParams:
    capacity_kwh: float
    night_hours: float
    intermediate_count: int = 0
    intermediate_hours: float = 0.0
    intermediate_power_kw: float = 150.0

    def __post_init__(self) -> None:
        if not (np.isfinite(self.capacity_kwh) and self.capacity_kwh >= 0):
            raise ValueError("capacity_kwh must be finite and >= 0")
        if not (np.isfinite(self.night_hours) and 0 < self.night_hours <= HOURS_PER_DAY):
            raise ValueError("night_hours must be within (0, 24]")
        if int(self.intermediate_count) != self.intermediate_count or self.intermediate_count < 0:
            raise ValueError("intermediate_count must be an integer >= 0")
        if self.intermediate_count > 0:
            if not (np.isfinite(self.intermediate_hours) and self.intermediate_hours > 0):
                raise ValueError("intermediate_hours must be finite and > 0")
            if not (np.isfinite(self.intermediate_power_kw) and self.intermediate_power_kw >= 0):
                raise ValueError("intermediate_power_kw must be finite and >= 0")

    @property
    def number_of_segments(self) -> int:
        return 1 + int(self.intermediate_count)

    def segment_charges_kwh(self, night_power_kw: float) -> np.ndarray:
        intermediate_energy_kwh = self.intermediate_power_kw * self.intermediate_hours
        night_energy_kwh = night_power_kw * self.night_hours
        number_of_intermediate_charges = self.number_of_segments - 1
        return np.array([night_energy_kwh] + [intermediate_energy_kwh] * number_of_intermediate_charges)


@dataclass(frozen=True)
class StorageSimulation:
    order: np.ndarray
    segment_start_storage_kwh: np.ndarray
    segment_deficit_kwh: np.ndarray
    segment_end_storage_kwh: np.ndarray

    @property
    def deficit_kwh(self) -> np.ndarray:
        return self.segment_deficit_kwh.sum(axis=1)

    @property
    def max_deficit_kwh(self) -> float:
        return float(np.max(self.deficit_kwh))


@dataclass(frozen=True)
class OptimizationResult:
    power_kw: float
    feasible: bool
    infeasible_days: np.ndarray


def check_demand(demand_kwh) -> np.ndarray:
    demand = np.asarray(demand_kwh, dtype=float)
    if demand.ndim != 1:
        raise ValueError(f"demand_kwh must be 1-D, got {demand.ndim} dimensions")
    if demand.size < 1:
        raise ValueError("demand_kwh must contain at least one day")
    if not np.all(np.isfinite(demand)):
        raise ValueError("demand_kwh must be finite (no NaN/inf)")
    if np.any(demand < 0):
        raise ValueError("demand_kwh must be >= 0")
    return demand


def simulation_order(demand_kwh: np.ndarray) -> np.ndarray:
    first_day = int(np.argmin(demand_kwh))
    return np.roll(np.arange(demand_kwh.size), -first_day)


def _simulate(demand: np.ndarray, night_power_kw: float, params: DepotParams) -> StorageSimulation:
    number_of_days = demand.size
    number_of_segments = params.number_of_segments
    charges_kwh = params.segment_charges_kwh(night_power_kw)
    segment_share_of_demand = 1.0 / number_of_segments
    order = simulation_order(demand)

    start_storage = np.empty((number_of_days, number_of_segments))
    deficit = np.empty((number_of_days, number_of_segments))
    end_storage = np.empty((number_of_days, number_of_segments))

    storage_kwh = 0.0
    for day in order:
        for segment in range(number_of_segments):
            storage_after_charging_kwh = min(
                params.capacity_kwh, storage_kwh + charges_kwh[segment]
            )
            segment_demand_kwh = demand[day] * segment_share_of_demand
            deficit_kwh = max(0.0, segment_demand_kwh - storage_after_charging_kwh)
            storage_kwh = max(0.0, storage_after_charging_kwh - segment_demand_kwh)

            start_storage[day, segment] = storage_after_charging_kwh
            deficit[day, segment] = deficit_kwh
            end_storage[day, segment] = storage_kwh
    return StorageSimulation(order, start_storage, deficit, end_storage)


def simulate_storage(demand_kwh, night_power_kw: float, params: DepotParams) -> StorageSimulation:
    return _simulate(check_demand(demand_kwh), night_power_kw, params)


def _has_deficit(demand: np.ndarray, night_power_kw: float, params: DepotParams) -> bool:
    return _simulate(demand, night_power_kw, params).max_deficit_kwh > DEFICIT_TOLERANCE_KWH


def optimize_night_power(
    demand_kwh, params: DepotParams, tolerance_kw: float = 1e-6
) -> OptimizationResult:
    demand = check_demand(demand_kwh)

    segment_demand_kwh = demand * (1.0 / params.number_of_segments)
    capacity_with_tolerance_kwh = params.capacity_kwh + DEFICIT_TOLERANCE_KWH
    days_above_capacity = np.flatnonzero(segment_demand_kwh > capacity_with_tolerance_kwh)
    if days_above_capacity.size:
        return OptimizationResult(float("nan"), False, days_above_capacity)

    lower_power_kw = 0.0
    upper_power_kw = params.capacity_kwh / params.night_hours

    if not _has_deficit(demand, lower_power_kw, params):
        return OptimizationResult(lower_power_kw, True, np.array([], dtype=int))

    simulation_at_upper_power = _simulate(demand, upper_power_kw, params)
    if simulation_at_upper_power.max_deficit_kwh > DEFICIT_TOLERANCE_KWH:
        daily_deficit_kwh = simulation_at_upper_power.deficit_kwh
        days_with_deficit = np.flatnonzero(daily_deficit_kwh > DEFICIT_TOLERANCE_KWH)
        return OptimizationResult(float("nan"), False, days_with_deficit)

    for _ in range(MAX_BISECTION_STEPS):
        if upper_power_kw - lower_power_kw < tolerance_kw:
            break
        middle_power_kw = 0.5 * (lower_power_kw + upper_power_kw)
        if _has_deficit(demand, middle_power_kw, params):
            lower_power_kw = middle_power_kw
        else:
            upper_power_kw = middle_power_kw
    return OptimizationResult(upper_power_kw, True, np.array([], dtype=int))
