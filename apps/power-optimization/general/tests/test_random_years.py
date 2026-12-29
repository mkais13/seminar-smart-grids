"""Tests für general.random_years (Optimierung vieler Zufallsjahre)."""

from __future__ import annotations

import numpy as np
import pytest

from general import (
    DepotParams,
    draw_random_years,
    median_power,
    optimize_night_power,
    optimize_random_years,
)


@pytest.mark.parametrize("intermediate_count", [0, 1, 2])
@pytest.mark.parametrize("capacity_kwh", [90.0, 110.0, 150.0, 400.0])
def test_matches_single_year_optimization(intermediate_count, capacity_kwh):
    demand = np.random.default_rng(1).uniform(10.0, 120.0, size=(30, 40))
    params = DepotParams(capacity_kwh, 8, intermediate_count, 0.1, 150.0)
    powers = optimize_random_years(demand, params)
    for year in range(demand.shape[1]):
        single = optimize_night_power(demand[:, year], params)
        assert np.isfinite(powers[year]) == single.feasible
        if single.feasible:
            assert powers[year] == pytest.approx(single.power_kw, abs=2e-3)


def test_draws_only_candidates_and_is_reproducible():
    candidates = [np.array([1.0, 2.0]), np.array([5.0]), np.array([7.0, 8.0, 9.0])]
    demand = draw_random_years(candidates, 500, rng_seed=3)
    assert demand.shape == (3, 500)
    for day, values in enumerate(candidates):
        assert set(np.unique(demand[day])) == set(values)
    np.testing.assert_array_equal(demand, draw_random_years(candidates, 500, rng_seed=3))


def test_same_bus_days_are_drawn_for_every_quantile():
    low = [np.array([1.0, 2.0, 3.0])] * 4
    high = [values * 10 for values in low]
    np.testing.assert_allclose(draw_random_years(low, 50, 0) * 10, draw_random_years(high, 50, 0))


def test_infeasible_years_count_in_the_median():
    assert median_power([10.0, 20.0, 30.0, np.inf, np.inf]) == 30.0
    assert median_power([10.0, np.inf, np.inf]) == np.inf
    # Bedarf 50 übersteigt die Kapazität im zweiten Jahr
    powers = optimize_random_years([[8.0, 50.0], [8.0, 8.0]], DepotParams(40.0, 8))
    assert powers[0] == pytest.approx(1.0, abs=2e-3)
    assert powers[1] == np.inf


@pytest.mark.parametrize("candidates", [[], [np.array([])], [np.array([-1.0])], [np.array([np.nan])]])
def test_invalid_candidates_raise(candidates):
    with pytest.raises(ValueError):
        draw_random_years(candidates, 5, 0)
