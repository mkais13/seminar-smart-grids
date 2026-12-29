"""Tests für general.evaluation (Monte-Carlo-Auswertung einer Auslegungsleistung)."""

from __future__ import annotations

import numpy as np
import pytest

from general import DepotParams, evaluate_design, optimize_night_power, simulate_storage

DEFICIT_TOLERANCE_KWH = 1e-9


def depot(capacity_kwh=150.0, intermediate_count=1) -> DepotParams:
    return DepotParams(capacity_kwh, 10, intermediate_count, 0.2, 150.0)


def test_deterministic_deficit_by_hand():
    # C = 10, P = 2, 8 h -> 16 kWh pro Nacht. Tag 0 (Bedarf 6) startet, Rest 4. Tag 1 (Bedarf 30):
    # Start min(10, 4 + 16) = 10, Defizit 20.
    result = evaluate_design(2.0, DepotParams(10.0, 8), [[6.0], [30.0]], n_years=5, warm_up=False)
    assert result["share_years_with_deficit"] == pytest.approx(1.0)
    assert result["mean_deficit_days"] == pytest.approx(1.0)
    assert result["p95_deficit_days"] == pytest.approx(1.0)
    assert result["mean_unserved_kwh"] == pytest.approx(20.0)
    assert result["max_deficit_kwh"] == pytest.approx(20.0)


@pytest.mark.parametrize("intermediate_count", [0, 1, 2])
@pytest.mark.parametrize("night_power_kw", [0.0, 2.0, 3.5, 5.0, 12.0])
def test_constant_samples_match_deterministic_simulation(intermediate_count, night_power_kw):
    demand = np.array([40.0, 120.0, 80.0, 100.0, 60.0])
    params = depot(intermediate_count=intermediate_count)
    samples = np.repeat(demand[:, None], 4, axis=1)

    simulation = simulate_storage(demand, night_power_kw, params)
    result = evaluate_design(
        night_power_kw, params, samples, n_years=25, rng_seed=3, warm_up=False
    )

    days_with_deficit = int(np.sum(simulation.deficit_kwh > DEFICIT_TOLERANCE_KWH))
    assert result["mean_deficit_days"] == pytest.approx(days_with_deficit)
    assert result["p95_deficit_days"] == pytest.approx(days_with_deficit)
    assert result["mean_unserved_kwh"] == pytest.approx(simulation.deficit_kwh.sum())
    assert result["max_deficit_kwh"] == pytest.approx(simulation.max_deficit_kwh)
    assert result["share_years_with_deficit"] == (1.0 if days_with_deficit else 0.0)


def test_warm_up_removes_deficit_of_empty_start():
    # C = 100, 10 kWh pro Nacht. Tag 0 (Bedarf 12) hat bei leerem Start ein Defizit von 2; im
    # laufenden Betrieb bleibt vom Vortag (Bedarf 0) genug übrig. Der Median von Tag 0 ist 0,
    # daher beginnt die Simulation dort.
    samples = np.array([[0.0, 0.0, 12.0], [1.0, 1.0, 1.0], [1.0, 1.0, 1.0]])
    params = DepotParams(100.0, 10)
    cold = evaluate_design(1.0, params, samples, n_years=200, warm_up=False)
    warm = evaluate_design(1.0, params, samples, n_years=200)
    assert 0.0 < cold["share_years_with_deficit"] < 1.0
    assert cold["max_deficit_kwh"] == pytest.approx(2.0)
    assert warm["share_years_with_deficit"] == 0.0


def test_intermediate_charge_reduces_deficit():
    # Mit P = 0 liefert nur die feste Ladung Energie.
    samples = np.full((3, 2), 100.0)
    with_charge = evaluate_design(0.0, depot(100.0), samples, n_years=5)
    without_charge = evaluate_design(0.0, depot(100.0, intermediate_count=0), samples, n_years=5)
    assert 0.0 < with_charge["max_deficit_kwh"] < without_charge["max_deficit_kwh"]


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("intermediate_count", [0, 1, 2])
def test_no_deficit_at_optimal_power_for_maximum_demand(seed, intermediate_count):
    base_demand = np.random.default_rng(seed).uniform(20.0, 120.0, size=6)
    # Skalierte Samples: gleiche Tagesrangfolge, daher gleicher Starttag der Simulation
    samples = base_demand[:, None] * np.array([0.7, 0.85, 1.0])[None, :]
    params = depot(capacity_kwh=300.0, intermediate_count=intermediate_count)
    optimum = optimize_night_power(samples.max(axis=1), params)
    assert optimum.feasible

    result = evaluate_design(optimum.power_kw, params, samples, n_years=200, rng_seed=1)
    assert result["share_years_with_deficit"] == 0.0
    assert result["max_deficit_kwh"] == 0.0
    # deutlich weniger Leistung ergibt Defizite (bei leerem Start, wie in der Optimierung)
    low = evaluate_design(
        0.5 * optimum.power_kw, params, samples, n_years=200, rng_seed=1, warm_up=False
    )
    assert low["max_deficit_kwh"] > 0.0


@pytest.mark.parametrize(
    "samples, night_power_kw, n_years",
    [
        (np.full(3, 1.0), 1.0, 2),  # nicht 2-D
        (np.full((3, 2), -1.0), 1.0, 2),  # negativ
        (np.full((3, 2), float("nan")), 1.0, 2),
        (np.full((3, 2), 1.0), float("nan"), 2),  # Leistung nan
        (np.full((3, 2), 1.0), -1.0, 2),
        (np.full((3, 2), 1.0), 1.0, 0),  # keine Jahre
    ],
)
def test_invalid_inputs_raise(samples, night_power_kw, n_years):
    with pytest.raises(ValueError):
        evaluate_design(night_power_kw, DepotParams(100.0, 8), samples, n_years=n_years)
