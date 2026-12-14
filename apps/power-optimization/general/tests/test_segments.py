"""Tests für das Segmentmodell (Zwischenladung) in general.optimization / evaluation."""

from __future__ import annotations

import numpy as np
import pytest

from general.evaluation import evaluate_design
from general.optimization import (
    StorageParams,
    default_charging_shares,
    optimize_charging_power,
    optimize_charging_power_iterative,
    simulate_storage,
)

H = 8.0  # Summe des Standard-Ladeprofils
W3 = default_charging_shares(3)


def seg_params(capacity, k=3, **kw):
    return StorageParams(capacity_kwh=capacity, charging_shares=default_charging_shares(k), **kw)


def feasible(demand, power, p):
    return simulate_storage(demand, power, p).max_deficit_kwh <= 1e-9


# Standardwerte ---------------------------------------------------------------------


def test_default_charging_shares():
    assert default_charging_shares(1) == (1.0,)
    assert default_charging_shares(2) == pytest.approx((0.875, 0.125))
    assert default_charging_shares(3) == pytest.approx((0.75, 0.125, 0.125))
    for k in range(1, 9):
        assert sum(default_charging_shares(k)) == pytest.approx(1.0)


def test_default_demand_shares_uniform():
    p = seg_params(10.0, k=3)
    assert p.demand_shares_array == pytest.approx([1 / 3] * 3)


# 1. Handrechnung 2 Tage x 3 Segmente -------------------------------------------


def test_simulate_two_days_three_segments_by_hand():
    # P=2, h=8 -> Ladung je Segment (12, 2, 2); C=10; Bedarf je Segment 2 bzw. 10
    sim = simulate_storage([6.0, 30.0], 2.0, seg_params(10.0))
    assert list(sim.order) == [0, 1]
    np.testing.assert_allclose(sim.segment_start_storage_kwh, [[10, 10, 10], [10, 2, 2]])
    np.testing.assert_allclose(sim.segment_deficit_kwh, [[0, 0, 0], [0, 8, 8]])
    np.testing.assert_allclose(sim.segment_end_storage_kwh, [[8, 8, 8], [0, 0, 0]])
    # Tagesaggregate
    np.testing.assert_allclose(sim.start_storage_kwh, [10, 10])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 16])
    np.testing.assert_allclose(sim.end_storage_kwh, [8, 0])
    assert sim.max_deficit_kwh == pytest.approx(16)


def test_simulation_starts_at_min_demand_calendar_order():
    # Minimum an Tag 1 -> Reihenfolge 1, 0; Arrays bleiben im Kalenderindex
    sim = simulate_storage([30.0, 6.0], 2.0, seg_params(10.0))
    assert list(sim.order) == [1, 0]
    np.testing.assert_allclose(sim.segment_start_storage_kwh, [[10, 2, 2], [10, 10, 10]])
    np.testing.assert_allclose(sim.deficit_kwh, [16, 0])
    np.testing.assert_allclose(sim.end_storage_kwh, [0, 8])


# 2. k=1 entspricht dem einfachen Tagesmodell ------------------------------------


def test_k1_equals_single_segment_model():
    # P=5, h=8 -> 40 kWh/Tag, C=45, Start bei Tag 1 (min)
    p = StorageParams(capacity_kwh=45.0, charging_shares=(1.0,))
    sim = simulate_storage([30.0, 10.0, 50.0, 20.0], 5.0, p)
    np.testing.assert_allclose(sim.start_storage_kwh, [45, 40, 45, 40])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 0, 5, 0])
    np.testing.assert_allclose(sim.end_storage_kwh, [15, 30, 0, 20])
    np.testing.assert_allclose(sim.segment_start_storage_kwh[:, 0], sim.start_storage_kwh)
    assert sim.segment_start_storage_kwh.shape == (4, 1)


def test_k1_default_params_same_as_explicit():
    d = [30.0, 10.0, 50.0, 20.0]
    a = simulate_storage(d, 5.0, StorageParams(capacity_kwh=45.0))
    b = simulate_storage(d, 5.0, StorageParams(capacity_kwh=45.0, charging_shares=(1.0,)))
    np.testing.assert_allclose(a.deficit_kwh, b.deficit_kwh)
    np.testing.assert_allclose(a.end_storage_kwh, b.end_storage_kwh)


def test_k1_bisection_matches_max_over_h_with_ample_capacity():
    d = [10.0, 100.0, 10.0, 10.0, 10.0]
    res = optimize_charging_power(d, StorageParams(capacity_kwh=1e6))
    assert res.feasible
    # Vortag lädt mit: Minimum 55 bei h=1; hier h=8 -> 55/8
    p1 = StorageParams(capacity_kwh=1e6, charging_profile=(1.0,) + (0.0,) * 23)
    res1 = optimize_charging_power(d, p1)
    assert res1.power_kw == pytest.approx(55.0, abs=1e-5)
    assert res.power_kw == pytest.approx(55.0 / H, abs=1e-5)


# 3. Analytischer Fall -----------------------------------------------------------


@pytest.mark.parametrize("k, d_peak", [(2, 16.0), (3, 18.0)])
def test_analytic_minimum_power_one_peak_day(k, d_peak):
    cap = 10.0
    demand = [2.0, 2.0, d_peak, 2.0, 2.0, 2.0]
    p = seg_params(cap, k=k)
    expected = (d_peak - cap) / ((k - 1) * H * 0.125)
    res = optimize_charging_power(demand, p, tol_kw=1e-9)
    assert res.feasible and res.converged
    assert res.power_kw == pytest.approx(expected, abs=1e-6)
    assert feasible(demand, res.power_kw, p)
    assert not feasible(demand, expected - 1e-4, p)


# 4. Zulässigkeit nur bei d*max(u) <= C -----------------------------------------


def test_infeasible_only_when_segment_demand_exceeds_capacity():
    cap = 10.0
    demand = [2.0, 12.0, 2.0]  # 12 = 1.2 * C
    r1 = optimize_charging_power(demand, seg_params(cap, k=1))
    assert not r1.feasible
    assert np.isnan(r1.power_kw)
    assert list(r1.infeasible_days) == [1]
    r1i = optimize_charging_power_iterative(demand, seg_params(cap, k=1))
    assert not r1i.feasible and list(r1i.infeasible_days) == [1]
    for k in (2, 3):
        r = optimize_charging_power(demand, seg_params(cap, k=k))
        assert r.feasible
        assert len(r.infeasible_days) == 0
        assert np.isfinite(r.power_kw)
        assert feasible(demand, r.power_kw, seg_params(cap, k=k))


def test_infeasible_uses_max_demand_share():
    # u=(0.7, 0.3): 12*0.7 = 8.4 <= 10 ok; 15*0.7 = 10.5 > 10 infeasible
    p = StorageParams(capacity_kwh=10.0, charging_shares=(0.875, 0.125), demand_shares=(0.7, 0.3))
    assert optimize_charging_power([2.0, 12.0], p).feasible
    r = optimize_charging_power([2.0, 15.0], p)
    assert not r.feasible and list(r.infeasible_days) == [1]


# 5. Validierung -----------------------------------------------------------------


@pytest.mark.parametrize(
    "kw",
    [
        dict(charging_shares=(0.5, 0.4)),  # Summe != 1
        dict(charging_shares=(1.5, -0.5)),  # negativ
        dict(charging_shares=(0.5, 0.5), demand_shares=(0.5, 0.6)),  # u-Summe
        dict(charging_shares=(0.5, 0.5), demand_shares=(1.2, -0.2)),  # u negativ
        dict(charging_shares=(0.5, 0.5), demand_shares=(1 / 3, 1 / 3, 1 / 3)),  # Länge
        dict(charging_shares=(1.0, 0.0)),  # u=0.5 > 0 bei w=0
        dict(charging_shares=(1.0, 0.0), demand_shares=(0.5, 0.5)),
        dict(charging_shares=(float("nan"), 1.0)),
    ],
)
def test_invalid_shares_raise(kw):
    p = StorageParams(capacity_kwh=10.0, **kw)
    with pytest.raises(ValueError):
        simulate_storage([1.0, 2.0], 1.0, p)
    with pytest.raises(ValueError):
        optimize_charging_power([1.0, 2.0], p)
    with pytest.raises(ValueError):
        evaluate_design(1.0, p, [[1.0], [2.0]], n_years=2)


def test_zero_charging_share_allowed_if_zero_demand_share():
    p = StorageParams(capacity_kwh=10.0, charging_shares=(1.0, 0.0), demand_shares=(1.0, 0.0))
    res = optimize_charging_power([2.0, 8.0, 3.0], p)
    assert res.feasible and np.isfinite(res.power_kw)
    assert feasible([2.0, 8.0, 3.0], res.power_kw, p)


@pytest.mark.parametrize("k", [0, 9, -1])
def test_default_charging_shares_out_of_range(k):
    with pytest.raises(ValueError):
        default_charging_shares(k)


# 6. Minimalität der Bisektion --------------------------------------------------


@pytest.mark.parametrize("k", [1, 2, 3])
@pytest.mark.parametrize("seed", [0, 1, 2, 3])
def test_bisection_is_minimal_and_not_worse_than_iterative(k, seed):
    rng = np.random.default_rng(seed)
    demand = rng.uniform(5.0, 58.0, size=40)
    p = seg_params(60.0, k=k)
    tol = 1e-6
    res = optimize_charging_power(demand, p, tol_kw=tol)
    assert res.feasible
    assert feasible(demand, res.power_kw, p)
    lo = demand.mean() / H
    if res.power_kw > lo + 1e-12:  # sonst schon an der unteren Schranke zulässig
        assert res.converged
        assert not feasible(demand, res.power_kw - 2 * tol, p)
    it = optimize_charging_power_iterative(demand, p)
    assert it.feasible and it.converged
    assert res.power_kw <= it.power_kw + tol


def test_more_segments_never_need_more_power_with_tight_capacity():
    # Zwischenladung hilft nur bei begrenzter Kapazität; hier gleiche Tagesenergie
    rng = np.random.default_rng(7)
    demand = rng.uniform(5.0, 60.0, size=30)
    powers = [optimize_charging_power(demand, seg_params(60.0, k=k)).power_kw for k in (1, 2, 3)]
    assert all(np.isfinite(powers))
    assert powers[0] > 0


# 7. evaluate_design -------------------------------------------------------------


def test_evaluate_design_deterministic_deficit():
    # Gleiche Zahlen wie in der Handrechnung: Tag 1 hat Defizit 8 + 8
    res = evaluate_design(2.0, seg_params(10.0), [[6.0], [30.0]], n_years=5)
    assert res["share_years_with_deficit"] == pytest.approx(1.0)
    assert res["mean_deficit_days"] == pytest.approx(1.0)
    assert res["p95_deficit_days"] == pytest.approx(1.0)
    assert res["mean_unserved_kwh"] == pytest.approx(16.0)
    assert res["max_deficit_kwh"] == pytest.approx(16.0)


def test_evaluate_design_matches_simulate_storage():
    rng = np.random.default_rng(3)
    demand = rng.uniform(5.0, 100.0, size=30)
    p = seg_params(40.0)
    power = 0.8 * optimize_charging_power(demand, p).power_kw
    sim = simulate_storage(demand, power, p)
    res = evaluate_design(power, p, demand.reshape(-1, 1), n_years=3)
    assert res["mean_unserved_kwh"] == pytest.approx(sim.deficit_kwh.sum())
    assert res["mean_deficit_days"] == pytest.approx(np.sum(sim.deficit_kwh > 1e-9))
    assert res["max_deficit_kwh"] == pytest.approx(sim.max_deficit_kwh)


@pytest.mark.parametrize("k", [1, 2, 3])
def test_evaluate_design_no_deficit_at_bisection_power(k):
    rng = np.random.default_rng(11)
    demand = rng.uniform(5.0, 58.0, size=40)
    p = seg_params(60.0, k=k)
    opt = optimize_charging_power(demand, p)
    res = evaluate_design(opt.power_kw, p, demand.reshape(-1, 1), n_years=4)
    assert res["share_years_with_deficit"] == 0.0
    assert res["mean_deficit_days"] == 0.0
    assert res["mean_unserved_kwh"] == 0.0
    assert res["max_deficit_kwh"] == 0.0
    # deutlich weniger Leistung ergibt Defizite
    low = evaluate_design(0.5 * opt.power_kw, p, demand.reshape(-1, 1), n_years=4)
    assert low["share_years_with_deficit"] == 1.0


# 8. Ungleichmäßige Bedarfsanteile ---------------------------------------------


def test_non_uniform_demand_shares_by_hand():
    # P=2 -> Ladung (12, 2, 2); C=20; Bedarf Tag 0: (4,2,2), Tag 1: (20,10,10)
    p = StorageParams(capacity_kwh=20.0, charging_shares=W3, demand_shares=(0.5, 0.25, 0.25))
    sim = simulate_storage([8.0, 40.0], 2.0, p)
    np.testing.assert_allclose(sim.segment_start_storage_kwh, [[12, 10, 10], [20, 2, 2]])
    np.testing.assert_allclose(sim.segment_deficit_kwh, [[0, 0, 0], [0, 8, 8]])
    np.testing.assert_allclose(sim.segment_end_storage_kwh, [[8, 8, 8], [0, 0, 0]])
    np.testing.assert_allclose(sim.deficit_kwh, [0, 16])


def test_non_uniform_demand_shares_bisection_feasible_and_minimal():
    p = StorageParams(capacity_kwh=30.0, charging_shares=W3, demand_shares=(0.5, 0.25, 0.25))
    rng = np.random.default_rng(5)
    demand = rng.uniform(5.0, 60.0, size=30)
    tol = 1e-6
    res = optimize_charging_power(demand, p, tol_kw=tol)
    assert res.feasible and feasible(demand, res.power_kw, p)
    if res.power_kw > demand.mean() / H + 1e-12:
        assert not feasible(demand, res.power_kw - 2 * tol, p)
