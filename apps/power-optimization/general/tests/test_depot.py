"""Tests für das Depotmodell mit festen Zwischenladungen (``fixed_charges_kwh``).

Geprüft werden nur öffentliche Schnittstellen: ``StorageParams.fixed_charges_kwh``,
``depot_intermediate_params``, ``simulate_storage``, ``optimize_charging_power``,
``optimize_charging_power_iterative`` und ``evaluate_design``.

Die Handrechnungen verwenden durchgehend dieselben Zahlen: Nachtladung 10 h (also
``P * h = 10 * P`` kWh pro Nacht), Zwischenladung 150 kW * 0,2 h = 30 kWh fest.
Für jedes Beispiel steht im Kommentar die Herleitung der optimalen Nachtleistung.
Eine unabhängige Referenzsimulation im Test prüft die Ergebnisse zusätzlich.
"""

from __future__ import annotations

import numpy as np
import pytest

from general import (
    StorageParams,
    depot_intermediate_params,
    evaluate_design,
    optimize_charging_power,
    optimize_charging_power_iterative,
    simulate_storage,
)

TOLERANZ_KW = 1e-5
DEFIZIT_TOLERANZ_KWH = 1e-9


# ---------------------------------------------------------------------------
# Hilfsfunktionen
# ---------------------------------------------------------------------------


def referenz_tagesdefizite(
    bedarf_kwh,
    leistung_kw: float,
    kapazitaet_kwh: float,
    ladestunden: float,
    ladeanteile,
    bedarfsanteile,
    feste_ladungen,
) -> np.ndarray:
    """Unabhängige Referenzsimulation (Kalenderreihenfolge, Start am minimalen Bedarf)."""
    bedarf = np.asarray(bedarf_kwh, dtype=float)
    reihenfolge = np.roll(np.arange(bedarf.size), -int(np.argmin(bedarf)))
    tagesdefizite = np.zeros(bedarf.size)
    speicher_kwh = 0.0
    for tag in reihenfolge:
        for segment in range(len(ladeanteile)):
            ladung_kwh = leistung_kw * ladestunden * ladeanteile[segment] + feste_ladungen[segment]
            start_kwh = min(kapazitaet_kwh, speicher_kwh + ladung_kwh)
            segmentbedarf_kwh = bedarf[tag] * bedarfsanteile[segment]
            tagesdefizite[tag] += max(0.0, segmentbedarf_kwh - start_kwh)
            speicher_kwh = max(0.0, start_kwh - segmentbedarf_kwh)
    return tagesdefizite


def tagesdefizite_der_parameter(bedarf_kwh, leistung_kw: float, parameter: StorageParams):
    """Referenzsimulation mit den Werten aus ``StorageParams`` (nur Depotmodell)."""
    return referenz_tagesdefizite(
        bedarf_kwh,
        leistung_kw,
        parameter.total_capacity_kwh,
        parameter.effective_hours,
        parameter.charging_shares_array,
        parameter.demand_shares_array,
        parameter.fixed_charges_array,
    )


def depot_parameter(kapazitaet_kwh=100.0, anzahl_zwischenladungen=1) -> StorageParams:
    """Standardfall der Handrechnungen: 10 h Nacht, 150 kW * 0,2 h = 30 kWh je Zwischenladung."""
    return depot_intermediate_params(
        kapazitaet_kwh,
        night_hours=10,
        n_intermediate=anzahl_zwischenladungen,
        intermediate_hours=0.2,
        intermediate_power_kw=150.0,
    )


def leistung_oder_unendlich(ergebnis) -> float:
    """Unzulässige Ergebnisse (nan) werden als unendlich große Leistung behandelt."""
    return float("inf") if not ergebnis.feasible else ergebnis.power_kw


def pruefe_minimalitaet(bedarf_kwh, parameter: StorageParams, ergebnis) -> None:
    """Kein Defizit bei P, aber Defizit knapp darunter (falls P > 0)."""
    assert ergebnis.feasible
    leistung_kw = ergebnis.power_kw
    assert simulate_storage(bedarf_kwh, leistung_kw, parameter).max_deficit_kwh <= (
        DEFIZIT_TOLERANZ_KWH
    )
    if leistung_kw > 0:
        knapp_darunter = simulate_storage(bedarf_kwh, leistung_kw * (1 - 1e-4), parameter)
        assert knapp_darunter.max_deficit_kwh > DEFIZIT_TOLERANZ_KWH


# ---------------------------------------------------------------------------
# 1. n = 0 entspricht dem Ein-Segment-Modell
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kapazitaet_kwh", [50.0, 120.0, 400.0])
@pytest.mark.parametrize("nachtstunden", [8, 7.5, 12])
@pytest.mark.parametrize(
    "bedarf_kwh",
    [[30.0, 40.0, 35.0, 20.0, 45.0], [10.0, 10.0, 10.0], [5.0, 48.0, 5.0, 49.0, 1.0, 30.0]],
)
def test_ohne_zwischenladung_entspricht_ein_segment_modell(
    kapazitaet_kwh, nachtstunden, bedarf_kwh
):
    depot = depot_intermediate_params(kapazitaet_kwh, nachtstunden, 0, intermediate_hours=1.0)
    ein_segment = StorageParams(kapazitaet_kwh, charging_profile=depot.charging_profile)

    assert depot.fixed_charges_kwh is None
    assert depot.n_segments == 1
    assert depot.effective_hours == pytest.approx(nachtstunden)

    ergebnis_depot = optimize_charging_power(bedarf_kwh, depot)
    ergebnis_ein_segment = optimize_charging_power(bedarf_kwh, ein_segment)
    assert ergebnis_depot.feasible == ergebnis_ein_segment.feasible
    assert ergebnis_depot.power_kw == ergebnis_ein_segment.power_kw
    np.testing.assert_array_equal(
        ergebnis_depot.infeasible_days, ergebnis_ein_segment.infeasible_days
    )


def test_ohne_zwischenladung_ignoriert_zwischenladeleistung():
    bedarf_kwh = [30.0, 40.0, 20.0]
    depot_schwach = depot_intermediate_params(100.0, 8, 0, 1.0, intermediate_power_kw=0.0)
    depot_stark = depot_intermediate_params(100.0, 8, 0, 1.0, intermediate_power_kw=500.0)
    assert (
        optimize_charging_power(bedarf_kwh, depot_schwach).power_kw
        == optimize_charging_power(bedarf_kwh, depot_stark).power_kw
    )


def test_depot_parameter_struktur_bei_zwei_zwischenladungen():
    parameter = depot_intermediate_params(100.0, 10, 2, 0.5, intermediate_power_kw=150.0)
    assert parameter.n_segments == 3
    assert tuple(parameter.charging_shares) == (1.0, 0.0, 0.0)
    np.testing.assert_allclose(parameter.demand_shares_array, [1 / 3, 1 / 3, 1 / 3])
    np.testing.assert_allclose(parameter.fixed_charges_array, [0.0, 75.0, 75.0])
    assert parameter.effective_hours == pytest.approx(10.0)


def test_zusatzkapazitaet_wird_zur_kapazitaet_addiert():
    parameter = depot_intermediate_params(
        80.0, 10, 1, 0.2, intermediate_power_kw=150.0, extra_capacity_kwh=20.0
    )
    assert parameter.total_capacity_kwh == pytest.approx(100.0)


# ---------------------------------------------------------------------------
# 2. Handgerechnete Beispiele
# ---------------------------------------------------------------------------


def test_beispiel_eine_zwischenladung_konstanter_bedarf():
    # C = 100, drei Tage je 40 kWh, Segmentbedarf 20 kWh.
    # Tag 0 startet leer: Segment 0 braucht 10 * P >= 20, also P = 2.
    # Danach reicht die feste Ladung (30 kWh) immer für Segment 1.
    bedarf_kwh = [40.0, 40.0, 40.0]
    parameter = depot_parameter()
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert ergebnis.feasible
    assert ergebnis.power_kw == pytest.approx(2.0, abs=TOLERANZ_KW)

    simulation = simulate_storage(bedarf_kwh, 2.0, parameter)
    # Segmentstart: Rest + Ladung; Tag 0: 20 | 0 + 30 = 30
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[0], [20.0, 30.0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[1], [30.0, 40.0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[2], [40.0, 50.0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[0], [0.0, 10.0])
    assert simulation.max_deficit_kwh == 0.0
    pruefe_minimalitaet(bedarf_kwh, parameter, ergebnis)


def test_beispiel_uebertrag_der_nacht_fuer_zwischensegment_noetig():
    # C = 100, drei Tage je 100 kWh, Segmentbedarf 50 kWh, feste Ladung 30 kWh.
    # Segment 1 braucht Rest(Segment 0) + 30 >= 50, also Rest >= 20,
    # also Start Segment 0 >= 70 und damit 10 * P >= 70: P = 7 (nicht nur 5).
    bedarf_kwh = [100.0, 100.0, 100.0]
    parameter = depot_parameter()
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert ergebnis.power_kw == pytest.approx(7.0, abs=TOLERANZ_KW)

    simulation = simulate_storage(bedarf_kwh, 7.0, parameter)
    for tag in range(3):
        np.testing.assert_allclose(simulation.segment_start_storage_kwh[tag], [70.0, 50.0])
        np.testing.assert_allclose(simulation.segment_end_storage_kwh[tag], [20.0, 0.0])
    assert simulation.max_deficit_kwh == 0.0

    # Mit P = 5 würde Segment 0 reichen, Segment 1 aber nicht: 20 kWh Defizit in Segment 1
    # (Rest 0 + 30 = 30 statt 50 an Tag 0; später je Tag weniger Übertrag, daher nur Summe prüfen).
    zu_wenig = simulate_storage(bedarf_kwh, 5.0, parameter)
    np.testing.assert_allclose(zu_wenig.segment_deficit_kwh[0], [0.0, 20.0])
    assert zu_wenig.max_deficit_kwh > 0.0
    pruefe_minimalitaet(bedarf_kwh, parameter, ergebnis)


def test_beispiel_zwei_zwischenladungen_uebertrag_ueber_zwei_segmente():
    # C = 100, Tagesbedarf 120, Segmentbedarf 40 (k = 3), feste Ladung 30 kWh.
    # Segment 2: Rest1 + 30 >= 40, also Rest1 >= 10.
    # Segment 1: Rest0 + 30 >= 40 + 10, also Rest0 >= 20.
    # Segment 0: 10 * P >= 40 + 20 = 60, also P = 6.
    bedarf_kwh = [120.0, 120.0, 120.0]
    parameter = depot_parameter(anzahl_zwischenladungen=2)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert ergebnis.power_kw == pytest.approx(6.0, abs=TOLERANZ_KW)

    simulation = simulate_storage(bedarf_kwh, 6.0, parameter)
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[0], [60.0, 50.0, 40.0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[0], [20.0, 10.0, 0.0])
    assert simulation.max_deficit_kwh == 0.0
    pruefe_minimalitaet(bedarf_kwh, parameter, ergebnis)


def test_beispiel_kapazitaetsgrenze_schneidet_ladung_ab():
    # C = 70, Bedarf [100, 0, 100], Segmentbedarf [50, 0, 50]. Start am Minimum (Tag 1).
    # Der Speicher läuft an Tag 1 über (70 + 30 = 100 -> 70) und an Tag 2 (70 + 70 -> 70).
    # Tag 0 wird zuletzt simuliert mit Rest 0: Start Segment 0 = 10 * P >= 70, also P = 7.
    bedarf_kwh = [100.0, 0.0, 100.0]
    parameter = depot_parameter(kapazitaet_kwh=70.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert ergebnis.feasible
    assert ergebnis.power_kw == pytest.approx(7.0, abs=TOLERANZ_KW)

    simulation = simulate_storage(bedarf_kwh, 7.0, parameter)
    np.testing.assert_array_equal(simulation.order, [1, 2, 0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[0], [70.0, 50.0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[1], [70.0, 70.0])
    np.testing.assert_allclose(simulation.segment_start_storage_kwh[2], [70.0, 50.0])
    np.testing.assert_allclose(simulation.segment_end_storage_kwh[1], [70.0, 70.0])
    assert np.all(simulation.segment_start_storage_kwh <= 70.0 + 1e-12)
    assert simulation.max_deficit_kwh == 0.0
    pruefe_minimalitaet(bedarf_kwh, parameter, ergebnis)


def test_beispiel_enge_kapazitaet_aendert_optimum_nicht():
    # Konstanter Bedarf 40 mit enger Kapazität C = 25: Segmentbedarf 20 <= 25 ist deckbar,
    # P = 2 bleibt optimal (Start Segment 0 = 20), der Speicher bleibt unter C.
    bedarf_kwh = [40.0, 40.0, 40.0]
    parameter = depot_parameter(kapazitaet_kwh=25.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)
    assert ergebnis.power_kw == pytest.approx(2.0, abs=TOLERANZ_KW)
    simulation = simulate_storage(bedarf_kwh, 2.0, parameter)
    assert np.all(simulation.segment_start_storage_kwh <= 25.0 + 1e-12)


# ---------------------------------------------------------------------------
# 3. Minimalität (Zufallsfälle gegen Referenzsimulation)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("zufallssamen", range(8))
@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2, 3])
def test_minimalitaet_bei_zufaelligem_bedarf(zufallssamen, anzahl_zwischenladungen):
    zufallsgenerator = np.random.default_rng(zufallssamen)
    bedarf_kwh = zufallsgenerator.uniform(10.0, 150.0, size=6)
    parameter = depot_parameter(
        kapazitaet_kwh=200.0, anzahl_zwischenladungen=anzahl_zwischenladungen
    )
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    if ergebnis.feasible:
        pruefe_minimalitaet(bedarf_kwh, parameter, ergebnis)
        # unabhängige Referenz bestätigt die Simulation des Pakets
        referenz = tagesdefizite_der_parameter(bedarf_kwh, ergebnis.power_kw, parameter)
        assert referenz.max() <= DEFIZIT_TOLERANZ_KWH
        if ergebnis.power_kw > 0:
            darunter = tagesdefizite_der_parameter(
                bedarf_kwh, ergebnis.power_kw * (1 - 1e-4), parameter
            )
            assert darunter.max() > DEFIZIT_TOLERANZ_KWH
    else:
        assert np.isnan(ergebnis.power_kw)


# ---------------------------------------------------------------------------
# 4. Nachtleistung 0
# ---------------------------------------------------------------------------


def test_nachtleistung_null_wenn_feste_ladung_reicht():
    # Bedarf [0, 0, 0, 100], C = 70: Die feste Ladung füllt den Speicher an den
    # Nulltagen bis C auf (30 -> 60 -> 70), Tag 3 braucht Start 70 und hat ihn.
    bedarf_kwh = [0.0, 0.0, 0.0, 100.0]
    parameter = depot_parameter(kapazitaet_kwh=70.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert ergebnis.feasible
    assert ergebnis.power_kw == 0.0
    assert ergebnis.converged
    assert simulate_storage(bedarf_kwh, 0.0, parameter).max_deficit_kwh == 0.0


def test_nachtleistung_null_bei_bedarf_null():
    parameter = depot_parameter()
    ergebnis = optimize_charging_power([0.0, 0.0, 0.0], parameter)
    assert ergebnis.feasible
    assert ergebnis.power_kw == 0.0


# ---------------------------------------------------------------------------
# 5. Unzulässige Fälle
# ---------------------------------------------------------------------------


def test_zwischensegment_auch_mit_vollem_speicher_nicht_deckbar():
    # C = 60, Bedarf 100 -> Segmentbedarf 50 <= 60, aber Segment 1 bekommt höchstens
    # 60 - 50 + 30 = 40 < 50: an jedem Tag 10 kWh Defizit, mit jeder Leistung.
    bedarf_kwh = [100.0, 100.0, 100.0]
    parameter = depot_parameter(kapazitaet_kwh=60.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert not ergebnis.feasible
    assert np.isnan(ergebnis.power_kw)
    assert not ergebnis.converged
    np.testing.assert_array_equal(ergebnis.infeasible_days, [0, 1, 2])
    # tatsächlich auch bei sehr großer Leistung nicht deckbar
    assert simulate_storage(bedarf_kwh, 1e6, parameter).max_deficit_kwh == pytest.approx(10.0)


def test_unzulaessige_tage_enthalten_nur_tage_mit_defizit_an_oberer_grenze():
    # Obere Grenze P = C / h = 6. Nur Tag 1 (Bedarf 100) hat Defizit (10 kWh).
    bedarf_kwh = [20.0, 100.0, 20.0]
    parameter = depot_parameter(kapazitaet_kwh=60.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert not ergebnis.feasible
    assert np.isnan(ergebnis.power_kw)
    np.testing.assert_array_equal(ergebnis.infeasible_days, [1])


def test_segmentbedarf_groesser_als_kapazitaet_wird_vorab_gemeldet():
    # C = 40, Segmentbedarf 50 an Tag 1 und 45 an Tag 3 > C: nie deckbar.
    bedarf_kwh = [10.0, 100.0, 10.0, 90.0]
    parameter = depot_parameter(kapazitaet_kwh=40.0)
    ergebnis = optimize_charging_power(bedarf_kwh, parameter)

    assert not ergebnis.feasible
    assert np.isnan(ergebnis.power_kw)
    np.testing.assert_array_equal(ergebnis.infeasible_days, [1, 3])
    assert ergebnis.iterations == 0


# ---------------------------------------------------------------------------
# 6. Monotonie-Eigenschaften (Zufallsfälle)
# ---------------------------------------------------------------------------


def zufallsbedarf(zufallssamen: int) -> np.ndarray:
    return np.random.default_rng(zufallssamen).uniform(0.0, 150.0, size=7)


@pytest.mark.parametrize("zufallssamen", range(10))
@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2])
def test_laengere_zwischenladung_erhoeht_nachtleistung_nie(zufallssamen, anzahl_zwischenladungen):
    bedarf_kwh = zufallsbedarf(zufallssamen)
    leistungen = []
    for zwischenstunden in (0.1, 0.2, 0.5, 1.0):
        parameter = depot_intermediate_params(
            250.0, 10, anzahl_zwischenladungen, zwischenstunden, intermediate_power_kw=150.0
        )
        leistungen.append(leistung_oder_unendlich(optimize_charging_power(bedarf_kwh, parameter)))
    for kuerzer, laenger in zip(leistungen[:-1], leistungen[1:]):
        assert laenger <= kuerzer + TOLERANZ_KW


@pytest.mark.parametrize("zufallssamen", range(10))
@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2])
def test_hoehere_zwischenleistung_erhoeht_nachtleistung_nie(zufallssamen, anzahl_zwischenladungen):
    bedarf_kwh = zufallsbedarf(zufallssamen)
    leistungen = []
    for zwischenleistung_kw in (50.0, 100.0, 150.0, 300.0):
        parameter = depot_intermediate_params(
            250.0,
            10,
            anzahl_zwischenladungen,
            0.2,
            intermediate_power_kw=zwischenleistung_kw,
        )
        leistungen.append(leistung_oder_unendlich(optimize_charging_power(bedarf_kwh, parameter)))
    for schwaecher, staerker in zip(leistungen[:-1], leistungen[1:]):
        assert staerker <= schwaecher + TOLERANZ_KW


@pytest.mark.parametrize("zufallssamen", range(10))
@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2])
def test_groessere_kapazitaet_erhoeht_nachtleistung_nie(zufallssamen, anzahl_zwischenladungen):
    bedarf_kwh = zufallsbedarf(zufallssamen)
    leistungen = []
    for kapazitaet_kwh in (80.0, 120.0, 200.0, 400.0, 1000.0):
        parameter = depot_parameter(kapazitaet_kwh, anzahl_zwischenladungen)
        leistungen.append(leistung_oder_unendlich(optimize_charging_power(bedarf_kwh, parameter)))
    for kleiner, groesser in zip(leistungen[:-1], leistungen[1:]):
        assert groesser <= kleiner + TOLERANZ_KW


# ---------------------------------------------------------------------------
# 7. Validierung
# ---------------------------------------------------------------------------

BEDARF_FUER_VALIDIERUNG = [30.0, 40.0, 20.0]


def parameter_mit_festen_ladungen(**ueberschrieben) -> StorageParams:
    grundwerte = dict(
        capacity_kwh=100.0,
        charging_shares=(1.0, 0.0),
        demand_shares=(0.5, 0.5),
        fixed_charges_kwh=(0.0, 30.0),
    )
    grundwerte.update(ueberschrieben)
    return StorageParams(**grundwerte)


def test_gueltige_feste_ladungen_mit_nullanteil_werden_akzeptiert():
    ergebnis = optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter_mit_festen_ladungen())
    assert ergebnis.feasible


@pytest.mark.parametrize(
    "feste_ladungen",
    [(0.0,), (0.0, 30.0, 30.0), (), (0.0, -1.0), (0.0, float("nan")), (float("inf"), 0.0)],
    ids=["zu_kurz", "zu_lang", "leer", "negativ", "nan", "unendlich"],
)
def test_ungueltige_feste_ladungen_werden_abgelehnt(feste_ladungen):
    parameter = parameter_mit_festen_ladungen(fixed_charges_kwh=feste_ladungen)
    with pytest.raises(ValueError):
        optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter)
    with pytest.raises(ValueError):
        simulate_storage(BEDARF_FUER_VALIDIERUNG, 1.0, parameter)


def test_erster_ladeanteil_null_mit_festen_ladungen_wird_abgelehnt():
    parameter = parameter_mit_festen_ladungen(charging_shares=(0.0, 1.0))
    with pytest.raises(ValueError):
        optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter)


def test_ladeanteile_muessen_auch_mit_festen_ladungen_summe_eins_haben():
    parameter = parameter_mit_festen_ladungen(charging_shares=(0.5, 0.0))
    with pytest.raises(ValueError):
        optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter)


def test_ladeanteil_null_ohne_feste_ladung_wird_bei_bedarf_abgelehnt():
    parameter = StorageParams(
        capacity_kwh=100.0, charging_shares=(1.0, 0.0), demand_shares=(0.5, 0.5)
    )
    with pytest.raises(ValueError):
        optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter)


def test_ladeanteil_null_ohne_feste_ladung_ist_ohne_bedarf_erlaubt():
    parameter = StorageParams(
        capacity_kwh=100.0, charging_shares=(1.0, 0.0), demand_shares=(1.0, 0.0)
    )
    assert optimize_charging_power(BEDARF_FUER_VALIDIERUNG, parameter).feasible


def test_depot_parameter_lehnt_ungueltige_eingaben_ab():
    with pytest.raises(ValueError):
        depot_intermediate_params(100.0, 0, 1, 0.2)  # Nachtstunden 0
    with pytest.raises(ValueError):
        depot_intermediate_params(100.0, 25, 1, 0.2)  # Nachtstunden > 24
    with pytest.raises(ValueError):
        depot_intermediate_params(100.0, 10, -1, 0.2)  # negative Anzahl
    with pytest.raises(ValueError):
        depot_intermediate_params(100.0, 10, 1, 0.0)  # Zwischenstunden 0
    with pytest.raises(ValueError):
        depot_intermediate_params(100.0, 10, 1, 0.2, intermediate_power_kw=-5.0)


# ---------------------------------------------------------------------------
# 8. Einfache Iteration unterstützt keine festen Ladungen
# ---------------------------------------------------------------------------


def test_iteration_lehnt_feste_ladungen_ab():
    with pytest.raises(ValueError):
        optimize_charging_power_iterative([40.0, 40.0, 40.0], depot_parameter())


def test_iteration_funktioniert_weiter_ohne_feste_ladungen():
    ergebnis = optimize_charging_power_iterative([40.0, 40.0, 40.0], StorageParams(100.0))
    assert ergebnis.feasible


# ---------------------------------------------------------------------------
# 9. evaluate_design
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2])
@pytest.mark.parametrize("leistung_kw", [0.0, 2.0, 3.5, 5.0, 12.0])
def test_auswertung_mit_konstanten_samples_entspricht_deterministischer_simulation(
    anzahl_zwischenladungen, leistung_kw
):
    bedarf_kwh = np.array([40.0, 120.0, 80.0, 100.0, 60.0])
    parameter = depot_parameter(
        kapazitaet_kwh=150.0, anzahl_zwischenladungen=anzahl_zwischenladungen
    )
    samples = np.repeat(bedarf_kwh[:, None], 4, axis=1)

    simulation = simulate_storage(bedarf_kwh, leistung_kw, parameter)
    kennzahlen = evaluate_design(leistung_kw, parameter, samples, n_years=25, rng_seed=3)

    tage_mit_defizit = int(np.sum(simulation.deficit_kwh > DEFIZIT_TOLERANZ_KWH))
    assert kennzahlen["mean_deficit_days"] == pytest.approx(tage_mit_defizit)
    assert kennzahlen["p95_deficit_days"] == pytest.approx(tage_mit_defizit)
    assert kennzahlen["mean_unserved_kwh"] == pytest.approx(simulation.deficit_kwh.sum())
    assert kennzahlen["max_deficit_kwh"] == pytest.approx(simulation.max_deficit_kwh)
    erwarteter_anteil = 1.0 if tage_mit_defizit > 0 else 0.0
    assert kennzahlen["share_years_with_deficit"] == erwarteter_anteil


def test_auswertung_beruecksichtigt_feste_ladungen():
    # Mit P = 0 liefert nur die feste Ladung Energie. Ohne sie (Ein-Segment-Modell,
    # gleiche Kapazität) wäre das Defizit größer.
    bedarf_kwh = np.array([100.0, 100.0, 100.0])
    samples = np.repeat(bedarf_kwh[:, None], 2, axis=1)
    mit_fester_ladung = evaluate_design(0.0, depot_parameter(), samples, n_years=5)
    ohne_feste_ladung = evaluate_design(0.0, StorageParams(100.0), samples, n_years=5)
    assert 0.0 < mit_fester_ladung["max_deficit_kwh"] < ohne_feste_ladung["max_deficit_kwh"]


@pytest.mark.parametrize("zufallssamen", range(6))
@pytest.mark.parametrize("anzahl_zwischenladungen", [1, 2])
def test_auswertung_ohne_defizit_bei_optimaler_leistung_fuer_maximalen_bedarf(
    zufallssamen, anzahl_zwischenladungen
):
    zufallsgenerator = np.random.default_rng(zufallssamen)
    grundbedarf_kwh = zufallsgenerator.uniform(20.0, 120.0, size=6)
    # Skalierte Samples: gleiche Tagesrangfolge, daher gleicher Starttag der Simulation
    samples = grundbedarf_kwh[:, None] * np.array([0.7, 0.85, 1.0])[None, :]
    maximaler_bedarf_kwh = samples.max(axis=1)

    parameter = depot_parameter(
        kapazitaet_kwh=300.0, anzahl_zwischenladungen=anzahl_zwischenladungen
    )
    ergebnis = optimize_charging_power(maximaler_bedarf_kwh, parameter)
    assert ergebnis.feasible

    kennzahlen = evaluate_design(ergebnis.power_kw, parameter, samples, n_years=200, rng_seed=1)
    assert kennzahlen["share_years_with_deficit"] == 0.0
    assert kennzahlen["mean_deficit_days"] == 0.0
    assert kennzahlen["max_deficit_kwh"] == 0.0


def test_auswertung_lehnt_ungueltige_feste_ladungen_ab():
    samples = np.full((3, 2), 40.0)
    with pytest.raises(ValueError):
        evaluate_design(
            1.0, parameter_mit_festen_ladungen(fixed_charges_kwh=(0.0, -1.0)), samples, n_years=2
        )


# ---------------------------------------------------------------------------
# 10. Gleichwertige Aufteilungen bei nicht bindender Kapazität
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bedarf_kwh",
    [
        [0.0, 400.0, 400.0],
        [0.0, 400.0, 0.0, 400.0],
        [0.0, 300.0, 300.0, 300.0],
        [0.0, 0.0, 0.0],
    ],
)
def test_zwei_halbstunden_und_eine_stunde_geben_gleiche_nachtleistung(bedarf_kwh):
    # Beide Varianten laden insgesamt 150 kWh am Tag zwischen. Bei sehr großer Kapazität
    # und einem Tag ohne Bedarf als Starttag kommt es nur auf die Gesamtenergie an.
    eine_stunde = depot_intermediate_params(1e6, 10, 1, 1.0, intermediate_power_kw=150.0)
    zwei_halbstunden = depot_intermediate_params(1e6, 10, 2, 0.5, intermediate_power_kw=150.0)
    leistung_eine_stunde = optimize_charging_power(bedarf_kwh, eine_stunde).power_kw
    leistung_zwei_halbstunden = optimize_charging_power(bedarf_kwh, zwei_halbstunden).power_kw
    assert leistung_zwei_halbstunden == pytest.approx(leistung_eine_stunde, abs=TOLERANZ_KW)
