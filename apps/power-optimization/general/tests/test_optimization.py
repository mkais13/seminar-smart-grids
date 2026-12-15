"""Tests für das Depotmodell in general.optimization (Handrechnungen, Bisektion, Validierung).

Die Handrechnungen mit Zwischenladung verwenden durchgehend dieselben Zahlen: Nachtladung
10 h (also ``P * 10`` kWh pro Nacht) und Zwischenladung 150 kW * 0,2 h = 30 kWh fest.
"""

from __future__ import annotations

import numpy as np
import pytest

from general import DepotParams, optimize_night_power, simulate_storage

TOLERANCE_KW = 1e-5
DEFICIT_TOLERANCE_KWH = 1e-9


def depot(capacity_kwh=100.0, intermediate_count=1, night_hours=10) -> DepotParams:
    """Standardfall der Handrechnungen: 10 h Nacht, 30 kWh je Zwischenladung."""
    return DepotParams(capacity_kwh, night_hours, intermediate_count, 0.2, 150.0)


def reference_deficits(demand, night_power_kw, params: DepotParams) -> np.ndarray:
    """Unabhängige Referenzsimulation (Tagesdefizite, Start am Tag mit minimalem Bedarf)."""
    demand = np.asarray(demand, dtype=float)
    deficits = np.zeros(demand.size)
    storage_kwh = 0.0
    for day in np.roll(np.arange(demand.size), -int(np.argmin(demand))):
        for segment in range(params.number_of_segments):
            if segment == 0:
                charge_kwh = night_power_kw * params.night_hours
            else:
                charge_kwh = params.intermediate_power_kw * params.intermediate_hours
            start_kwh = min(params.capacity_kwh, storage_kwh + charge_kwh)
            segment_demand_kwh = demand[day] / params.number_of_segments
            deficits[day] += max(0.0, segment_demand_kwh - start_kwh)
            storage_kwh = max(0.0, start_kwh - segment_demand_kwh)
    return deficits


def assert_minimal(demand, params: DepotParams, result) -> None:
    """Kein Defizit bei P, aber Defizit knapp darunter (falls P > 0)."""
    assert result.feasible
    at_power = simulate_storage(demand, result.power_kw, params)
    assert at_power.max_deficit_kwh <= DEFICIT_TOLERANCE_KWH
    if result.power_kw > 0:
        slightly_less = simulate_storage(demand, result.power_kw * (1 - 1e-4), params)
        assert slightly_less.max_deficit_kwh > DEFICIT_TOLERANCE_KWH


# 1. Speicherregel von Hand (ein Segment) -----------------------------------------

DEMAND = [30.0, 10.0, 50.0, 20.0]  # P = 5 kW, 8 h -> 40 kWh pro Nacht, C = 45


def test_simulation_starts_at_minimum_demand_and_wraps():
    simulation = simulate_storage(DEMAND, 5.0, DepotParams(45.0, 8))
    np.testing.assert_array_equal(simulation.order, [1, 2, 3, 0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[:, 0], [45, 40, 45, 40])
    np.testing.assert_allclose(simulation.deficit_kwh, [0, 0, 5, 0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[:, 0], [15, 30, 0, 20])
    assert simulation.max_deficit_kwh == pytest.approx(5.0)


def test_simulation_capacity_clips_storage():
    simulation = simulate_storage([10.0, 10.0, 10.0], 100.0, DepotParams(25.0, 8))
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[:, 0], [25, 25, 25])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[:, 0], [15, 15, 15])
    assert simulation.max_deficit_kwh == 0.0


def test_night_hours_scale_the_nightly_charge():
    simulation = simulate_storage([10.0, 10.0], 5.0, DepotParams(1e6, 4))  # 20 kWh pro Nacht
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[:, 0], [20, 30])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[:, 0], [10, 20])


# 2. Bisektion ohne Zwischenladung ------------------------------------------------


def test_constant_demand_power_is_demand_over_hours():
    result = optimize_night_power([100.0] * 10, DepotParams(100.0, 8))
    assert result.feasible
    assert result.power_kw == pytest.approx(100.0 / 8, abs=TOLERANCE_KW)


def test_bisection_minimum_with_peak_day():
    # Bedarf 10, 100, 10, 10, 10 bei 1 h: Tag 0 lädt schon für Tag 1, das Minimum ist 55 kW
    # (mean / h = 28 kW wäre zu wenig).
    demand = [10.0, 100.0, 10.0, 10.0, 10.0]
    params = DepotParams(1000.0, 1)
    result = optimize_night_power(demand, params)
    assert result.power_kw == pytest.approx(55.0, abs=TOLERANCE_KW)
    assert_minimal(demand, params, result)


@pytest.mark.parametrize("seed", range(5))
def test_bisection_is_minimal_for_random_demand(seed):
    demand = np.random.default_rng(seed).uniform(5.0, 100.0, size=40)
    params = DepotParams(float(demand.max()) * 3, 8)
    assert_minimal(demand, params, optimize_night_power(demand, params))


@pytest.mark.parametrize("seed", range(5))
def test_larger_capacity_never_increases_power(seed):
    demand = np.random.default_rng(seed).uniform(5.0, 100.0, size=40)
    powers = [
        optimize_night_power(demand, DepotParams(float(demand.max()) * factor, 8)).power_kw
        for factor in (1.0, 1.5, 2.0, 4.0, 20.0)
    ]
    assert all(later <= earlier + TOLERANCE_KW for earlier, later in zip(powers, powers[1:]))


# 3. Handgerechnete Beispiele mit Zwischenladung ----------------------------------


def test_example_one_intermediate_charge_constant_demand():
    # C = 100, drei Tage je 40 kWh, Segmentbedarf 20 kWh. Tag 0 startet leer: Segment 0
    # braucht 10 * P >= 20, also P = 2. Danach reicht die feste Ladung (30 kWh) für Segment 1.
    demand = [40.0, 40.0, 40.0]
    result = optimize_night_power(demand, depot())
    assert result.power_kw == pytest.approx(2.0, abs=TOLERANCE_KW)

    simulation = simulate_storage(demand, 2.0, depot())
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[0], [20.0, 30.0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[1], [30.0, 40.0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[0], [0.0, 10.0])
    assert simulation.max_deficit_kwh == 0.0
    assert_minimal(demand, depot(), result)


def test_example_night_carry_over_is_needed_for_intermediate_segment():
    # C = 100, Tagesbedarf 100, Segmentbedarf 50, feste Ladung 30. Segment 1 braucht
    # Rest(Segment 0) + 30 >= 50, also Rest >= 20, also Start Segment 0 >= 70: P = 7 (nicht 5).
    demand = [100.0, 100.0, 100.0]
    result = optimize_night_power(demand, depot())
    assert result.power_kw == pytest.approx(7.0, abs=TOLERANCE_KW)

    simulation = simulate_storage(demand, 7.0, depot())
    for day in range(3):
        np.testing.assert_allclose(simulation.segment_start_storage_kwh[day], [70.0, 50.0])
        np.testing.assert_allclose(simulation.segment_end_storage_kwh[day], [20.0, 0.0])
    # Mit P = 5 reicht Segment 0, Segment 1 nicht: 20 kWh Defizit an Tag 0
    too_little = simulate_storage(demand, 5.0, depot())
    np.testing.assert_allclose(too_little.segment_deficit_kwh[0], [0.0, 20.0])
    assert_minimal(demand, depot(), result)


def test_example_two_intermediate_charges_carry_over_across_segments():
    # C = 100, Tagesbedarf 120, Segmentbedarf 40 (k = 3), feste Ladung 30.
    # Segment 2: Rest1 + 30 >= 40 -> Rest1 >= 10. Segment 1: Rest0 + 30 >= 40 + 10 -> Rest0 >= 20.
    # Segment 0: 10 * P >= 40 + 20 -> P = 6.
    demand = [120.0, 120.0, 120.0]
    params = depot(intermediate_count=2)
    result = optimize_night_power(demand, params)
    assert result.power_kw == pytest.approx(6.0, abs=TOLERANCE_KW)

    simulation = simulate_storage(demand, 6.0, params)
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[0], [60.0, 50.0, 40.0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[0], [20.0, 10.0, 0.0])
    assert_minimal(demand, params, result)


def test_example_capacity_cuts_off_charging():
    # C = 70, Bedarf [100, 0, 100], Segmentbedarf [50, 0, 50]. Start am Minimum (Tag 1).
    # Tag 0 wird zuletzt simuliert mit Rest 0: Start Segment 0 = 10 * P >= 70, also P = 7.
    demand = [100.0, 0.0, 100.0]
    params = depot(capacity_kwh=70.0)
    result = optimize_night_power(demand, params)
    assert result.power_kw == pytest.approx(7.0, abs=TOLERANCE_KW)

    simulation = simulate_storage(demand, 7.0, params)
    np.testing.assert_array_equal(simulation.order, [1, 2, 0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[1], [70.0, 70.0])
    assert np.all(simulation.segment_start_storage_kwh <= 70.0 + 1e-12)
    assert_minimal(demand, params, result)


def test_night_power_zero_when_fixed_charge_is_enough():
    # Bedarf [0, 0, 0, 100], C = 70: Die feste Ladung füllt den Speicher an den Nulltagen
    # auf (30 -> 60 -> 70), Tag 3 braucht Start 70 und hat ihn.
    result = optimize_night_power([0.0, 0.0, 0.0, 100.0], depot(capacity_kwh=70.0))
    assert result.feasible
    assert result.power_kw == 0.0


@pytest.mark.parametrize("seed", range(8))
@pytest.mark.parametrize("intermediate_count", [1, 2, 3])
def test_random_demand_matches_reference_simulation(seed, intermediate_count):
    demand = np.random.default_rng(seed).uniform(10.0, 150.0, size=6)
    params = depot(capacity_kwh=200.0, intermediate_count=intermediate_count)
    result = optimize_night_power(demand, params)
    if not result.feasible:
        assert np.isnan(result.power_kw)
        return
    assert reference_deficits(demand, result.power_kw, params).max() <= DEFICIT_TOLERANCE_KWH
    if result.power_kw > 0:
        below = reference_deficits(demand, result.power_kw * (1 - 1e-4), params)
        assert below.max() > DEFICIT_TOLERANCE_KWH


# 4. Unzulässige Fälle ------------------------------------------------------------


def test_segment_demand_above_capacity_is_reported_upfront():
    # C = 40, Segmentbedarf 50 an Tag 1 und 45 an Tag 3 > C: mit keiner Leistung deckbar.
    result = optimize_night_power([10.0, 100.0, 10.0, 90.0], depot(capacity_kwh=40.0))
    assert not result.feasible
    assert np.isnan(result.power_kw)
    np.testing.assert_array_equal(result.infeasible_days, [1, 3])


def test_infeasible_when_intermediate_segment_cannot_be_covered():
    # C = 60, Bedarf 100 -> Segmentbedarf 50 <= 60, aber Segment 1 bekommt höchstens
    # 60 - 50 + 30 = 40 < 50: an jedem Tag 10 kWh Defizit, mit jeder Leistung.
    demand = [100.0, 100.0, 100.0]
    result = optimize_night_power(demand, depot(capacity_kwh=60.0))
    assert not result.feasible
    assert np.isnan(result.power_kw)
    np.testing.assert_array_equal(result.infeasible_days, [0, 1, 2])
    huge_power = simulate_storage(demand, 1e6, depot(capacity_kwh=60.0))
    assert huge_power.max_deficit_kwh == pytest.approx(10.0)


def test_infeasible_days_only_contain_days_with_deficit_at_upper_bound():
    result = optimize_night_power([20.0, 100.0, 20.0], depot(capacity_kwh=60.0))
    assert not result.feasible
    np.testing.assert_array_equal(result.infeasible_days, [1])


def test_demand_equal_to_capacity_is_feasible():
    assert optimize_night_power([10.0, 100.0, 10.0], DepotParams(100.0, 8)).feasible


# 5. Monotonie und Gleichwertigkeit -----------------------------------------------


@pytest.mark.parametrize("seed", range(5))
def test_longer_or_stronger_intermediate_charge_never_increases_power(seed):
    demand = np.random.default_rng(seed).uniform(0.0, 150.0, size=7)

    def power(hours, power_kw):
        params = DepotParams(250.0, 10, 2, hours, power_kw)
        result = optimize_night_power(demand, params)
        return result.power_kw if result.feasible else float("inf")

    by_hours = [power(hours, 150.0) for hours in (0.1, 0.2, 0.5, 1.0)]
    by_power = [power(0.2, power_kw) for power_kw in (50.0, 100.0, 150.0, 300.0)]
    for powers in (by_hours, by_power):
        assert all(later <= earlier + TOLERANCE_KW for earlier, later in zip(powers, powers[1:]))


@pytest.mark.parametrize("demand", [[0.0, 400.0, 400.0], [0.0, 300.0, 300.0, 300.0], [0.0, 0.0]])
def test_two_half_hours_equal_one_hour_if_capacity_does_not_bind(demand):
    # Beide Varianten laden 150 kWh am Tag zwischen; bei riesiger Kapazität und einem
    # Tag ohne Bedarf als Starttag zählt nur die Gesamtenergie.
    one_hour = optimize_night_power(demand, DepotParams(1e6, 10, 1, 1.0, 150.0))
    two_half_hours = optimize_night_power(demand, DepotParams(1e6, 10, 2, 0.5, 150.0))
    assert two_half_hours.power_kw == pytest.approx(one_hour.power_kw, abs=TOLERANCE_KW)


# 6. Validierung -------------------------------------------------------------------


@pytest.mark.parametrize(
    "demand",
    [[], [1.0, -1.0], [1.0, float("nan")], [1.0, float("inf")], [[1.0, 2.0], [3.0, 4.0]]],
)
def test_invalid_demand_raises(demand):
    with pytest.raises(ValueError):
        simulate_storage(demand, 1.0, DepotParams(10.0, 8))
    with pytest.raises(ValueError):
        optimize_night_power(demand, DepotParams(10.0, 8))


@pytest.mark.parametrize(
    "arguments",
    [
        (-1.0, 8),  # Kapazität negativ
        (float("nan"), 8),
        (float("inf"), 8),
        (100.0, 0),  # Nachtstunden 0
        (100.0, 25),  # Nachtstunden > 24
        (100.0, 10, -1, 0.2),  # negative Anzahl
        (100.0, 10, 1.5, 0.2),  # Anzahl nicht ganzzahlig
        (100.0, 10, 1, 0.0),  # Zwischenstunden 0
        (100.0, 10, 1, 0.2, -5.0),  # negative Zwischenleistung
    ],
)
def test_invalid_params_raise(arguments):
    with pytest.raises(ValueError):
        DepotParams(*arguments)


def test_intermediate_settings_are_ignored_without_intermediate_charges():
    weak = DepotParams(100.0, 8, 0, 0.0, 0.0)
    strong = DepotParams(100.0, 8, 0, 5.0, 500.0)
    demand = [30.0, 40.0, 20.0]
    weak_result = optimize_night_power(demand, weak)
    strong_result = optimize_night_power(demand, strong)
    assert weak_result.power_kw == strong_result.power_kw
