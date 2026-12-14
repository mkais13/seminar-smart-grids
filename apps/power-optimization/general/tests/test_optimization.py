"""Tests für das Busdepot-Speichermodell in general.optimization."""

from __future__ import annotations

import numpy as np
import pytest

from general.optimization import (
    StorageParams,
    optimize_charging_power,
    optimize_charging_power_iterative,
    simulate_storage,
)

TOL = 1e-6
H = 8.0  # Summe des Standard-Ladeprofils

# 10, 100, 10, 10, 10 mit h = 1: mean/h = 28 ist unzulässig, das Minimum ist 55,
# die iterative Regel springt auf 82.
ONE_HOUR = (1.0,) + (0.0,) * 23
OVERSHOOT_DEMAND = [10.0, 100.0, 10.0, 10.0, 10.0]


def params(capacity=1e6, **kw):
    return StorageParams(capacity_kwh=capacity, **kw)


def is_feasible(demand, power, p, start_index=None):
    sim = simulate_storage(demand, power, p, start_index=start_index)
    return sim.max_deficit_kwh <= 1e-9


def random_series(seed, n=40):
    rng = np.random.default_rng(seed)
    return rng.uniform(5.0, 100.0, size=n)


# 1. simulate_storage von Hand -------------------------------------------------

DEMAND = [30.0, 10.0, 50.0, 20.0]  # P = 5 kW, h = 8 -> 40 kWh/Tag, C = 45


def test_simulate_default_start_is_argmin():
    sim = simulate_storage(DEMAND, 5.0, params(45.0))
    np.testing.assert_array_equal(sim.order, [1, 2, 3, 0])
    np.testing.assert_allclose(sim.start_storage_kwh, [45, 40, 45, 40])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 0, 5, 0])
    np.testing.assert_allclose(sim.end_storage_kwh, [15, 30, 0, 20])
    assert sim.max_deficit_kwh == pytest.approx(5.0)


def test_simulate_start_index_zero():
    sim = simulate_storage(DEMAND, 5.0, params(45.0), start_index=0)
    np.testing.assert_array_equal(sim.order, [0, 1, 2, 3])
    np.testing.assert_allclose(sim.start_storage_kwh, [40, 45, 45, 40])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 0, 5, 0])
    np.testing.assert_allclose(sim.end_storage_kwh, [10, 35, 0, 20])


def test_simulate_start_index_rotation_wraps():
    sim = simulate_storage(DEMAND, 5.0, params(45.0), start_index=2)
    np.testing.assert_array_equal(sim.order, [2, 3, 0, 1])
    np.testing.assert_allclose(sim.start_storage_kwh, [45, 45, 40, 40])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 0, 10, 0])
    np.testing.assert_allclose(sim.end_storage_kwh, [15, 35, 0, 20])


def test_simulate_capacity_clips_start_storage():
    sim = simulate_storage([10.0, 10.0, 10.0], 100.0, params(25.0))
    np.testing.assert_allclose(sim.start_storage_kwh, [25, 25, 25])
    np.testing.assert_allclose(sim.end_storage_kwh, [15, 15, 15])
    assert sim.max_deficit_kwh == 0.0


def test_simulate_uses_factor_and_extra_capacity():
    # C_eff = 20 * 2 + 5 = 45
    p = params(20.0, intermediate_charging_factor=2.0, extra_capacity_kwh=5.0)
    assert p.total_capacity_kwh == pytest.approx(45.0)
    sim = simulate_storage(DEMAND, 5.0, p)
    np.testing.assert_allclose(sim.start_storage_kwh, [45, 40, 45, 40])


def test_simulate_charging_profile_hours():
    prof = (0.5,) * 8 + (0.0,) * 16  # h = 4
    p = params(1e6, charging_profile=prof)
    assert p.effective_hours == pytest.approx(4.0)
    sim = simulate_storage([10.0, 10.0], 5.0, p)  # 20 kWh/Tag
    np.testing.assert_allclose(sim.start_storage_kwh, [20, 30])
    np.testing.assert_allclose(sim.end_storage_kwh, [10, 20])


# 2. konstanter Bedarf ----------------------------------------------------------


@pytest.mark.parametrize("solver", [optimize_charging_power, optimize_charging_power_iterative])
def test_constant_demand_power_is_demand_over_hours(solver):
    res = solver([100.0] * 10, params(100.0))
    assert res.feasible and res.converged
    assert res.power_kw == pytest.approx(100.0 / H)
    assert res.simulation.max_deficit_kwh <= 1e-9


# 3. Bisektion: Zulässigkeit und Minimalität ---------------------------------------


def test_bisection_feasible_and_minimal():
    demand = OVERSHOOT_DEMAND
    p = params(1000.0, charging_profile=ONE_HOUR)
    res = optimize_charging_power(demand, p, tol_kw=TOL)
    assert res.converged
    assert res.power_kw == pytest.approx(55.0, abs=2 * TOL)
    assert is_feasible(demand, res.power_kw, p)
    assert not is_feasible(demand, res.power_kw - TOL, p)


@pytest.mark.parametrize("seed", range(5))
def test_bisection_feasible_and_minimal_random(seed):
    demand = random_series(seed)
    p = params(float(demand.max()) * 3)
    res = optimize_charging_power(demand, p, tol_kw=TOL)
    assert res.feasible
    assert is_feasible(demand, res.power_kw, p)
    assert res.simulation.max_deficit_kwh <= 1e-9
    if res.power_kw > demand.mean() / H + TOL:  # nicht der frühe Rückgabezweig
        assert not is_feasible(demand, res.power_kw - TOL, p)


# 4. Bisektion <= Iteration ---------------------------------------------------


@pytest.mark.parametrize("seed", range(8))
def test_bisection_not_worse_than_iterative(seed):
    demand = random_series(seed, n=30)
    p = params(float(demand.max()) * 2)
    bis = optimize_charging_power(demand, p, tol_kw=TOL)
    it = optimize_charging_power_iterative(demand, p)
    assert it.converged and it.feasible
    assert is_feasible(demand, it.power_kw, p)
    assert bis.power_kw <= it.power_kw + TOL


# 5. unzulässige Tage ----------------------------------------------------------


@pytest.mark.parametrize("solver", [optimize_charging_power, optimize_charging_power_iterative])
def test_demand_above_capacity_is_infeasible(solver):
    demand = [10.0, 200.0, 10.0, 150.0]
    res = solver(demand, params(100.0))
    assert res.feasible is False
    assert np.isnan(res.power_kw)
    np.testing.assert_array_equal(res.infeasible_days, [1, 3])
    assert res.simulation is None


def test_factor_makes_infeasible_case_feasible():
    demand = [10.0, 200.0, 10.0, 150.0]
    assert not optimize_charging_power(demand, params(100.0)).feasible
    res = optimize_charging_power(demand, params(100.0, intermediate_charging_factor=2.0))
    assert res.feasible
    assert res.infeasible_days.size == 0
    assert np.isfinite(res.power_kw)


def test_extra_capacity_makes_infeasible_case_feasible():
    demand = [10.0, 200.0, 10.0]
    assert not optimize_charging_power(demand, params(100.0)).feasible
    assert optimize_charging_power(demand, params(100.0, extra_capacity_kwh=100.0)).feasible


def test_demand_equal_capacity_is_feasible():
    res = optimize_charging_power([10.0, 100.0, 10.0], params(100.0))
    assert res.feasible


# 6. Monotonie in der Kapazität -------------------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_larger_capacity_never_increases_power(seed):
    demand = random_series(seed)
    dmax = float(demand.max())
    powers = [
        optimize_charging_power(demand, params(dmax * k), tol_kw=TOL).power_kw
        for k in (1.0, 1.5, 2.0, 4.0, 20.0)
    ]
    assert all(b <= a + 2 * TOL for a, b in zip(powers, powers[1:]))


@pytest.mark.parametrize("seed", range(5))
def test_larger_factor_never_increases_power(seed):
    demand = random_series(seed)
    dmax = float(demand.max())
    powers = [
        optimize_charging_power(
            demand, params(dmax, intermediate_charging_factor=f), tol_kw=TOL
        ).power_kw
        for f in (1.0, 1.5, 2.0, 5.0)
    ]
    assert all(b <= a + 2 * TOL for a, b in zip(powers, powers[1:]))


# 7. Schranken -------------------------------------------------------------------


@pytest.mark.parametrize("seed", range(6))
def test_power_within_bounds(seed):
    demand = random_series(seed)
    p = params(float(demand.max()) * (1 + seed % 3))
    for solver in (optimize_charging_power, optimize_charging_power_iterative):
        res = solver(demand, p)
        assert demand.mean() / H - 1e-9 <= res.power_kw <= demand.max() / H + 1e-6


# 8. Überschwingen der Iteration ------------------------------------------------------


def test_iterative_overshoots_bisection_minimum():
    p = params(1000.0, charging_profile=ONE_HOUR)
    mean_power = np.mean(OVERSHOOT_DEMAND)
    assert mean_power == pytest.approx(28.0)
    # erste Iterierte ist unzulässig
    assert not is_feasible(OVERSHOOT_DEMAND, mean_power, p)

    bis = optimize_charging_power(OVERSHOOT_DEMAND, p, tol_kw=TOL)
    it = optimize_charging_power_iterative(OVERSHOOT_DEMAND, p)

    assert bis.power_kw == pytest.approx(55.0, abs=2 * TOL)
    assert it.converged
    assert it.power_history_kw[0] == pytest.approx(28.0)
    assert it.power_kw == pytest.approx(82.0)  # 28 + Defizit 54 am ersten Defizittag
    assert it.power_kw > bis.power_kw + 1.0
    assert is_feasible(OVERSHOOT_DEMAND, it.power_kw, p)


# 9. Validierung ---------------------------------------------------------------


@pytest.mark.parametrize(
    "demand",
    [[], [1.0, -1.0], [1.0, float("nan")], [1.0, float("inf")], [[1.0, 2.0], [3.0, 4.0]]],
)
def test_invalid_demand_raises(demand):
    with pytest.raises(ValueError):
        simulate_storage(demand, 1.0, params())
    with pytest.raises(ValueError):
        optimize_charging_power(demand, params())
    with pytest.raises(ValueError):
        optimize_charging_power_iterative(demand, params())


@pytest.mark.parametrize(
    "kwargs",
    [
        {"charging_profile": (1.0,) * 23},
        {"charging_profile": (1.0,) * 25},
        {"charging_profile": (1.5,) + (0.0,) * 23},
        {"charging_profile": (-0.1,) + (1.0,) * 23},
        {"charging_profile": (float("nan"),) + (1.0,) * 23},
        {"charging_profile": (0.0,) * 24},
        {"extra_capacity_kwh": -1.0},
        {"extra_capacity_kwh": float("nan")},
        {"intermediate_charging_factor": 0.99},
        {"intermediate_charging_factor": float("nan")},
    ],
)
def test_invalid_params_raise(kwargs):
    for fn in (optimize_charging_power, optimize_charging_power_iterative):
        with pytest.raises(ValueError):
            fn([1.0, 2.0], params(10.0, **kwargs))


@pytest.mark.parametrize("cap", [-1.0, float("nan"), float("inf")])
def test_invalid_capacity_raises(cap):
    with pytest.raises(ValueError):
        optimize_charging_power([1.0, 2.0], params(cap))


@pytest.mark.parametrize("idx", [-1, 3, 100])
def test_start_index_out_of_range_raises(idx):
    with pytest.raises(ValueError):
        simulate_storage([1.0, 2.0, 3.0], 1.0, params(), start_index=idx)


# 10. Ergebnisfelder -----------------------------------------------------------


def test_bisection_result_fields_and_bracket_history():
    p = params(1000.0, charging_profile=ONE_HOUR)
    res = optimize_charging_power(OVERSHOOT_DEMAND, p, tol_kw=TOL)
    assert res.feasible and res.converged
    assert res.iterations > 0
    assert res.infeasible_days.size == 0
    hist = res.bracket_history_kw
    assert len(hist) == res.iterations + 1
    assert hist[0] == (pytest.approx(28.0), pytest.approx(100.0))
    widths = [hi - lo for lo, hi in hist]
    assert all(b < a for a, b in zip(widths, widths[1:]))
    for (lo0, hi0), (lo1, hi1) in zip(hist, hist[1:]):
        assert lo1 >= lo0 and hi1 <= hi0
        assert (hi1 - lo1) == pytest.approx((hi0 - lo0) / 2)
    assert widths[-1] < TOL
    assert res.power_kw == hist[-1][1]


def test_bisection_early_return_when_mean_feasible():
    res = optimize_charging_power([50.0] * 5, params(50.0))
    assert res.converged and res.iterations == 1
    assert res.power_kw == pytest.approx(50.0 / H)


def test_bisection_max_iter_not_converged():
    p = params(1000.0, charging_profile=ONE_HOUR)
    res = optimize_charging_power(OVERSHOOT_DEMAND, p, tol_kw=1e-12, max_iter=3)
    assert res.iterations == 3
    assert res.converged is False
    assert is_feasible(OVERSHOOT_DEMAND, res.power_kw, p)  # hi bleibt zulässig


def test_iterative_result_fields():
    p = params(1000.0, charging_profile=ONE_HOUR)
    res = optimize_charging_power_iterative(OVERSHOOT_DEMAND, p)
    assert res.converged and res.iterations == len(res.power_history_kw) > 0
    assert res.power_history_kw == sorted(res.power_history_kw)
    assert res.power_history_kw[-1] == res.power_kw


def test_iterative_max_iter_not_converged():
    p = params(1000.0, charging_profile=ONE_HOUR)
    res = optimize_charging_power_iterative(OVERSHOOT_DEMAND, p, max_iter=1)
    assert res.iterations == 1
    assert res.converged is False
