"""Kleinste konstante Ladeleistung, mit der ein Busdepot-Speicher jeden Tag abdeckt.

Einheiten: Energie in kWh, Leistung in kW, Zeit in h.

WAS MACHT DIESES MODUL?
=======================
1. Speichersimulation (``simulate_storage``): Ein Bus hat einen Speicher mit
   Kapazität ``C``. Bei gegebener Ladeleistung ``P`` wird Tag für Tag durchgerechnet,
   wie voll der Speicher ist und ob der Tagesbedarf gedeckt werden kann. Fehlt
   Energie, entsteht ein "Defizit".
2. Bisektion (``optimize_charging_power``): Gesucht ist die KLEINSTE Leistung ``P``,
   bei der über das ganze Jahr kein Defizit auftritt. Mehr Leistung hilft immer
   (oder schadet zumindest nie). Deshalb wird das Intervall [untere, obere Leistung]
   so lange halbiert, bis es kleiner als die Toleranz ``tol_kw`` ist.
3. Einfache Iteration (``optimize_charging_power_iterative``): die ursprüngliche
   Vorlage, nur zum Vergleich erhalten (sie überschießt).

Jeder Tag wird in ``k`` Segmente geteilt (``k = len(charging_shares)``). Jedes Segment
lädt zuerst und fährt dann. Mehrere Segmente = Zwischenladungen während des Tages.

KLEINES RECHENBEISPIEL (ein Tag, eine Zwischenladung, k = 2)
-----------------------------------------------------------
Kapazität C = 30 kWh, Nachtladung P * h = 2,5 kW * 8 h = 20 kWh (Segment 0),
feste Zwischenladung 10 kWh (Segment 1), Tagesbedarf 24 kWh, Bedarfsanteile je 0,5
(also 12 kWh je Segment), Speicher zu Tagesbeginn leer (0 kWh)::

    Segment 0: Start = min(30, 0 + 20) = 20   Bedarf 12   Defizit 0   Rest = 20 - 12 = 8
    Segment 1: Start = min(30, 8 + 10) = 18   Bedarf 12   Defizit 0   Rest = 18 - 12 = 6

Kein Defizit, also ist ``P = 2,5 kW`` für diesen Tag ausreichend. Der Rest (6 kWh) geht
in den nächsten Tag über.

DIE KERNREGEL (je Segment j an Tag t)::

    Ladung             = P * h * charging_shares[j]  (+ fixed_charges_kwh[j], falls gesetzt)
    Speicher am Start  = min(C, Rest des Vorsegments + Ladung)
    Segmentbedarf      = demand[t] * demand_shares[j]
    Defizit            = max(0, Segmentbedarf - Speicher am Start)
    Rest               = max(0, Speicher am Start - Segmentbedarf)   # nach Defizit: 0

Dabei ist ``h`` die Summe des Ladeprofils (Ladestunden pro Tag) und
``C = capacity_kwh * intermediate_charging_factor + extra_capacity_kwh``. Das Tages-
defizit ist die Summe der Segmentdefizite. ``P`` ist zulässig, wenn kein Segment ein
Defizit über ``DEFICIT_TOL_KWH`` hat. Simuliert wird ein Durchlauf über das Jahr mit
Wrap-around (nach dem letzten Tag kommt wieder der erste) und leerem Anfangsspeicher.

Anteile (Standard „nachts lang, zwischendurch kurz“): k=1 [1], k=2 [0.875, 0.125],
k=3 [0.75, 0.125, 0.125] (8 h -> 6 h + 1 h + 1 h); die Bedarfsanteile sind
standardmäßig 1/k. Das Segmentmodell ist die bevorzugte, physikalisch konsistente
Beschreibung der Zwischenladung, weil Laden nur innerhalb des Tages hilft.

Alternative (zum Vergleich beibehalten): ``intermediate_charging_factor`` multipliziert
die Kapazität (C = capacity * factor) bei einem Segment pro Tag. Das ist optimistisch,
da so auch über mehrere Tage bis ``C`` gepuffert werden darf.

UNZULÄSSIGE TAGE
----------------
Segmente mit ``demand[t] * demand_shares[j] > C`` können mit keiner Leistung gedeckt
werden. Der Tag wird in ``infeasible_days`` (Kalenderindizes) gemeldet, und die
Optimierung liefert ohne Suche ein unzulässiges Ergebnis (``power_kw = nan``).

BISEKTION: SUCHINTERVALL
------------------------
Zulässigkeit ist monoton in ``P`` (mehr Leistung senkt nie einen Segment-Startspeicher).
Ohne feste Ladung gilt: untere Grenze ``mean(demand) / h`` (Energiebilanz, notwendig),
obere Grenze ``max_t,j(demand[t] * demand_shares[j] / (h * charging_shares[j]))``
(hinreichend: jedes Segment wird aus leerem Speicher voll geladen). Anteile mit
``charging_shares[j] = 0`` und ``demand_shares[j] > 0`` werden abgelehnt (ein solches
Segment wäre nur aus dem Übertrag versorgbar, und die obere Schranke existierte nicht).
Segmente mit ``demand_shares[j] = 0`` dürfen beliebige Ladeanteile haben.

FESTE ZWISCHENLADUNGEN (Depotladung je Bus)
-------------------------------------------
``StorageParams.fixed_charges_kwh`` addiert je Segment eine feste Energie, unabhängig
von ``P``: ``Ladung[j] = P * h * charging_shares[j] + fixed[j]`` (Standard ``None`` =
keine). ``depot_intermediate_params`` baut daraus das Hamburger Depotmodell: Nachtladung
mit ``P`` (``charging_shares = (1, 0, ..)``) und ``n`` Zwischenladungen mit fester
Leistung (z. B. 150 kW) und fester Dauer; der Tag hat ``k = 1 + n`` Segmente mit gleichen
Bedarfsanteilen. Dann darf ``charging_shares[j] = 0`` für ``j >= 1`` sein
(``charging_shares[0] > 0`` ist Pflicht). Die Bisektion nutzt in diesem Fall untere Grenze
0 und obere Grenze ``C / (h * charging_shares[0])`` (Nachtladung allein füllt den Speicher
von leer; größere Leistung ändert nichts mehr, weil der Startspeicher bei ``C`` sättigt).
Hat die Simulation bei der oberen Grenze noch ein Defizit, können die Zwischensegmente
nicht gedeckt werden (Übertrag + feste Ladung reichen nicht): Ergebnis unzulässig
(``power_kw = nan``), ``infeasible_days`` enthält dann die Tage mit Defizit bei der
oberen Grenze. Reicht schon ``P = 0``, wird 0 zurückgegeben.
``optimize_charging_power_iterative`` unterstützt feste Zwischenladungen nicht
(``ValueError``).

ARRAY-KONVENTION
----------------
Alle Arrays, die dieses Modul zurückgibt, sind in *Kalenderreihenfolge*, d. h. Index
``i`` gehört zu ``demand_kwh[i]``. ``StorageSimulation.order`` gibt die Reihenfolge an,
in der die Tage simuliert wurden (standardmäßig die Rotation, die beim Tag mit
minimalem Bedarf beginnt).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np

HOURS_PER_DAY = 24
DEFICIT_TOL_KWH = 1e-9
SHARE_SUM_TOL = 1e-6


# ---------------------------------------------------------------------------
# 1. Datenklassen
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StorageParams:
    """Alle Eingabeparameter des Speichers (Kapazität, Ladeprofil, Segmente, ...)."""

    capacity_kwh: float
    # zusätzliche Kapazität (kWh), die nach Anwendung des Faktors addiert wird
    extra_capacity_kwh: float = 0.0
    # Anteil der Volleistung, der in jeder Stunde des Tages verfügbar ist (24 Werte in [0, 1])
    charging_profile: Sequence[float] = (1.0,) * 8 + (0.0,) * 16
    # Multiplikator für capacity_kwh zur Modellierung der Zwischenladung (>= 1); die
    # gesamten Ladestunden bleiben sum(charging_profile)
    intermediate_charging_factor: float = 1.0
    # Segmente innerhalb des Tages: Ladezeitanteil je Segment (Summe 1); die
    # Segmentzahl ist k = len(charging_shares) (Standard: eines pro Tag)
    charging_shares: Sequence[float] = (1.0,)
    # Anteil am Tagesbedarf je Segment (Summe 1); None = gleich 1/k
    demand_shares: Sequence[float] | None = None
    # feste Ladeenergie (kWh) je Segment, unabhängig von der Leistung P; None = keine.
    # Länge = n_segments, Werte endlich und >= 0. Erlaubt charging_shares mit Nullen.
    fixed_charges_kwh: Sequence[float] | None = None

    @property
    def has_fixed_charges(self) -> bool:
        """True, wenn feste Zwischenladungen gesetzt sind."""
        return self.fixed_charges_kwh is not None

    @property
    def fixed_charges_array(self) -> np.ndarray:
        """Feste Ladeenergie je Segment als Array (lauter Nullen, wenn keine gesetzt)."""
        if self.fixed_charges_kwh is None:
            return np.zeros(self.n_segments)
        return np.asarray(self.fixed_charges_kwh, dtype=float)

    @property
    def n_segments(self) -> int:
        """Anzahl der Segmente pro Tag (k)."""
        return len(self.charging_shares)

    @property
    def charging_shares_array(self) -> np.ndarray:
        """Ladezeitanteile je Segment als Array."""
        return np.asarray(self.charging_shares, dtype=float)

    @property
    def demand_shares_array(self) -> np.ndarray:
        """Bedarfsanteile je Segment als Array (Standard: alle gleich 1/k)."""
        if self.demand_shares is None:
            return np.full(self.n_segments, 1.0 / max(self.n_segments, 1))
        return np.asarray(self.demand_shares, dtype=float)

    @property
    def total_capacity_kwh(self) -> float:
        """Kapazität C = capacity * Faktor + extra_capacity (Faktor 1 beim Segmentmodell)."""
        return self.capacity_kwh * self.intermediate_charging_factor + self.extra_capacity_kwh

    @property
    def effective_hours(self) -> float:
        """Ladestunden pro Tag h = Summe des Ladeprofils."""
        return float(np.sum(np.asarray(self.charging_profile, dtype=float)))


@dataclass(frozen=True)
class StorageSimulation:
    """Ergebnis einer Speichersimulation (alle Arrays in Kalenderreihenfolge)."""

    start_storage_kwh: np.ndarray  # Ladezustand zu Tagesbeginn (nach der ersten Ladung)
    deficit_kwh: np.ndarray  # je Tag: Summe der Segmentdefizite
    end_storage_kwh: np.ndarray  # Zustand am Tagesende
    order: np.ndarray  # Tagesindizes in Simulationsreihenfolge
    # Arrays je Segment, Form (n_days, k), Kalenderreihenfolge
    segment_start_storage_kwh: np.ndarray | None = None
    segment_deficit_kwh: np.ndarray | None = None
    segment_end_storage_kwh: np.ndarray | None = None

    @property
    def max_deficit_kwh(self) -> float:
        """Größtes Tagesdefizit über alle Tage."""
        return float(np.max(self.deficit_kwh))


@dataclass(frozen=True)
class OptimizationResult:
    """Ergebnis einer Leistungsoptimierung."""

    power_kw: float  # finale konstante Ladeleistung (nan, wenn unzulässig)
    feasible: bool  # False, wenn ein Segmentbedarf > C oder (feste Ladung) Defizit bei hi
    # Kalenderindizes der Tage mit Segmentbedarf > C bzw. (feste Ladung) mit Defizit bei hi
    infeasible_days: np.ndarray
    iterations: int  # Anzahl simulierter Leistungen bzw. Bisektionsschritte
    converged: bool  # False, wenn max_iter erreicht wurde
    bracket_history_kw: list[tuple[float, float]] = field(default_factory=list)  # (lo, hi)
    power_history_kw: list[float] = field(default_factory=list)  # Iterationsverlauf
    simulation: StorageSimulation | None = None  # finale Simulation, Kalenderreihenfolge


# ---------------------------------------------------------------------------
# 2. Parameter-Helfer
# ---------------------------------------------------------------------------


def default_charging_shares(number_of_segments: int) -> tuple[float, ...]:
    """Ladezeitanteile „nachts lang, zwischendurch kurz“ für ``number_of_segments`` Segmente.

    Jede Zwischenladung erhält 1/8 der gesamten Ladezeit (8 h -> 1 h), das erste
    (Nacht-)Segment den Rest: 1 Segment (1,), 2 Segmente (0.875, 0.125),
    3 Segmente (0.75, 0.125, 0.125).

    Eingabe: Segmentzahl zwischen 1 und 8. Rückgabe: Tupel der Ladeanteile (Summe 1).
    """
    if not 1 <= number_of_segments <= 8:
        raise ValueError("number of segments must be within [1, 8]")
    number_of_intermediate_charges = number_of_segments - 1
    night_share = 1.0 - number_of_intermediate_charges / 8
    return (night_share,) + (1 / 8,) * number_of_intermediate_charges


def depot_intermediate_params(
    capacity_kwh: float,
    night_hours: float,
    n_intermediate: int,
    intermediate_hours: float,
    intermediate_power_kw: float = 150.0,
    extra_capacity_kwh: float = 0.0,
) -> StorageParams:
    """Baut das Depotmodell mit Nachtladung (Leistung ``P`` gesucht) und festen Zwischenladungen.

    Nachtladung: ``night_hours`` volle Stunden (0 < h <= 24, Bruchteile als Teilstunde im
    Ladeprofil). Dazu ``n_intermediate`` Zwischenladungen am Depot mit fester Leistung
    ``intermediate_power_kw`` für ``intermediate_hours`` (zusätzlich zur Nachtladung, je
    Bus, ohne Depotspitze). Der Tag hat ``k = 1 + n`` Segmente mit Bedarfsanteilen 1/k;
    Segment 0 lädt ``P * night_hours``, Segment ``j >= 1`` die feste Energie
    ``intermediate_power_kw * intermediate_hours``. Bei ``n = 0`` ist das exakt das
    Ein-Segment-Modell ohne feste Ladung.

    Rückgabe: fertige ``StorageParams``.
    """
    if not (np.isfinite(night_hours) and 0 < night_hours <= HOURS_PER_DAY):
        raise ValueError("night_hours must be within (0, 24]")
    if int(n_intermediate) != n_intermediate or n_intermediate < 0:
        raise ValueError("n_intermediate must be an integer >= 0")

    # Ladeprofil: volle Nachtstunden mit 1.0, eine eventuelle Teilstunde, Rest 0.0
    full_hours = int(night_hours)
    partial_hour_list = [night_hours - full_hours] * (full_hours < HOURS_PER_DAY)
    charging_profile = [1.0] * full_hours + partial_hour_list
    charging_profile += [0.0] * (HOURS_PER_DAY - len(charging_profile))

    number_of_intermediate_charges = int(n_intermediate)
    if number_of_intermediate_charges == 0:
        return StorageParams(
            capacity_kwh=capacity_kwh,
            extra_capacity_kwh=extra_capacity_kwh,
            charging_profile=charging_profile,
        )

    if not (np.isfinite(intermediate_hours) and intermediate_hours > 0):
        raise ValueError("intermediate_hours must be finite and > 0")
    if not (np.isfinite(intermediate_power_kw) and intermediate_power_kw >= 0):
        raise ValueError("intermediate_power_kw must be finite and >= 0")

    number_of_segments = 1 + number_of_intermediate_charges
    fixed_energy_per_intermediate_charge_kwh = intermediate_power_kw * intermediate_hours
    return StorageParams(
        capacity_kwh=capacity_kwh,
        extra_capacity_kwh=extra_capacity_kwh,
        charging_profile=charging_profile,
        # Segment 0 = Nachtladung (variabel mit P), alle weiteren laden nur fest
        charging_shares=(1.0,) + (0.0,) * number_of_intermediate_charges,
        demand_shares=(1.0 / number_of_segments,) * number_of_segments,
        fixed_charges_kwh=(0.0,)
        + (fixed_energy_per_intermediate_charge_kwh,) * number_of_intermediate_charges,
    )


# ---------------------------------------------------------------------------
# 3. Eingabeprüfung
# ---------------------------------------------------------------------------


def validate_inputs(demand_kwh, params: StorageParams) -> np.ndarray:
    """Prüft Bedarf und Parameter und wirft bei Fehlern ``ValueError``.

    Eingabe: Tagesbedarf in kWh (eine Zahl pro Tag) und ``StorageParams``.
    Rückgabe: der Bedarf als 1-D-Float-Array.
    """
    demand = np.asarray(demand_kwh, dtype=float)
    if demand.ndim != 1:
        raise ValueError(f"demand_kwh must be 1-D, got {demand.ndim} dimensions")
    if demand.size < 1:
        raise ValueError("demand_kwh must contain at least one day")
    if not np.all(np.isfinite(demand)):
        raise ValueError("demand_kwh must be finite (no NaN/inf)")
    if np.any(demand < 0):
        raise ValueError("demand_kwh must be >= 0")

    charging_profile = np.asarray(params.charging_profile, dtype=float)
    if charging_profile.shape != (HOURS_PER_DAY,):
        raise ValueError(
            f"charging_profile must have {HOURS_PER_DAY} values, "
            f"got shape {charging_profile.shape}"
        )
    profile_is_finite = np.all(np.isfinite(charging_profile))
    if not profile_is_finite or np.any(charging_profile < 0) or np.any(charging_profile > 1):
        raise ValueError("charging_profile values must be within [0, 1]")
    if not params.effective_hours > 0:
        raise ValueError("effective charging hours (sum of profile) must be > 0")
    if not (np.isfinite(params.capacity_kwh) and params.capacity_kwh >= 0):
        raise ValueError("capacity_kwh must be finite and >= 0")
    if not (np.isfinite(params.extra_capacity_kwh) and params.extra_capacity_kwh >= 0):
        raise ValueError("extra_capacity_kwh must be finite and >= 0")
    factor = params.intermediate_charging_factor
    if not (np.isfinite(factor) and factor >= 1):
        raise ValueError("intermediate_charging_factor must be finite and >= 1")
    _validate_shares(params)
    return demand


def _validate_shares(params: StorageParams) -> None:
    """Prüft Lade-, Bedarfs- und feste Ladeanteile je Segment (wirft ``ValueError``)."""
    charging_shares = params.charging_shares_array
    if charging_shares.ndim != 1 or charging_shares.size < 1:
        raise ValueError("charging_shares must be a non-empty 1-D sequence")
    demand_shares = params.demand_shares_array
    if demand_shares.shape != charging_shares.shape:
        raise ValueError("demand_shares must have the same length as charging_shares")

    for name, shares in (
        ("charging_shares", charging_shares),
        ("demand_shares", demand_shares),
    ):
        if not np.all(np.isfinite(shares)) or np.any(shares < 0):
            raise ValueError(f"{name} must be finite and >= 0")
        if abs(float(shares.sum()) - 1.0) > SHARE_SUM_TOL:
            raise ValueError(f"{name} must sum to 1")

    if params.has_fixed_charges:
        fixed_charges = np.asarray(params.fixed_charges_kwh, dtype=float)
        if fixed_charges.shape != charging_shares.shape:
            raise ValueError("fixed_charges_kwh must have the same length as charging_shares")
        if not np.all(np.isfinite(fixed_charges)) or np.any(fixed_charges < 0):
            raise ValueError("fixed_charges_kwh must be finite and >= 0")
        if not charging_shares[0] > 0:
            raise ValueError("with fixed charges the first charging share must be > 0")
    else:
        segment_has_demand_but_no_charging = (charging_shares <= 0) & (demand_shares > 0)
        if np.any(segment_has_demand_but_no_charging):
            raise ValueError("a segment with demand share > 0 needs a charging share > 0")


def _infeasible_days(
    demand_kwh: np.ndarray, demand_shares: np.ndarray, capacity_kwh: float
) -> np.ndarray:
    """Kalenderindizes der Tage, an denen ein Segmentbedarf größer als die Kapazität ist.

    Solche Tage sind mit keiner Ladeleistung deckbar. Geprüft wird das größte
    Segment (größter Bedarfsanteil) gegen die Kapazität (plus Toleranz).
    """
    largest_segment_demand_kwh = demand_kwh * float(np.max(demand_shares))
    return np.flatnonzero(largest_segment_demand_kwh > capacity_kwh + DEFICIT_TOL_KWH)


# ---------------------------------------------------------------------------
# 4. Speichersimulation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _SimulationSetup:
    """Alles, was die Simulation außer der Leistung ``P`` braucht (bleibt bei der Suche fix)."""

    demand_kwh: np.ndarray  # Tagesbedarf, Form (number_of_days,), Kalenderreihenfolge
    charging_hours_per_day: float  # h = Summe des Ladeprofils
    capacity_kwh: float  # C
    simulation_order: np.ndarray  # Tagesindizes in der Reihenfolge der Simulation
    charging_shares: np.ndarray  # Ladezeitanteile je Segment, Form (number_of_segments,)
    demand_shares: np.ndarray  # Bedarfsanteile je Segment, Form (number_of_segments,)
    fixed_charges_kwh: np.ndarray | None  # feste Ladung je Segment oder None


def _build_simulation_setup(
    demand_kwh: np.ndarray, params: StorageParams, simulation_order: np.ndarray
) -> _SimulationSetup:
    """Sammelt die (bereits geprüften) Eingaben für die Simulation in einem Objekt."""
    fixed_charges_kwh = params.fixed_charges_array if params.has_fixed_charges else None
    return _SimulationSetup(
        demand_kwh=demand_kwh,
        charging_hours_per_day=params.effective_hours,
        capacity_kwh=params.total_capacity_kwh,
        simulation_order=simulation_order,
        charging_shares=params.charging_shares_array,
        demand_shares=params.demand_shares_array,
        fixed_charges_kwh=fixed_charges_kwh,
    )


def _simulation_order(demand_kwh: np.ndarray, start_index: int | None = None) -> np.ndarray:
    """Reihenfolge, in der die Tage simuliert werden (Rotation der Kalendertage).

    Ohne ``start_index`` beginnt die Simulation am Tag mit dem kleinsten Bedarf, sonst
    am angegebenen Tag. Danach folgen die übrigen Tage mit Wrap-around.
    Rückgabe: Array der Tagesindizes, z. B. ``[2, 3, 0, 1]``.
    """
    if start_index is None:
        first_day = int(np.argmin(demand_kwh))
    else:
        if not 0 <= start_index < demand_kwh.size:
            raise ValueError(f"start_index {start_index} out of range [0, {demand_kwh.size})")
        first_day = int(start_index)
    return np.roll(np.arange(demand_kwh.size), -first_day)


def _simulate(setup: _SimulationSetup, power_kw: float) -> StorageSimulation:
    """Rechnet den Speicher für eine feste Leistung Tag für Tag und Segment für Segment durch.

    Eingabe: die festen Simulationsdaten und die Ladeleistung ``power_kw``.
    Rückgabe: ``StorageSimulation`` mit allen Zuständen in Kalenderreihenfolge.
    """
    demand_kwh = setup.demand_kwh
    number_of_days = demand_kwh.size
    number_of_segments = setup.charging_shares.size

    # Ergebnis-Tabellen: eine Zeile pro Kalendertag, eine Spalte pro Segment
    storage_at_segment_start_table = np.empty((number_of_days, number_of_segments))
    deficit_table = np.empty((number_of_days, number_of_segments))
    storage_at_segment_end_table = np.empty((number_of_days, number_of_segments))

    # Ladeenergie je Segment: Leistung * Ladestunden * Ladeanteil (+ feste Ladung)
    charge_per_segment_kwh = power_kw * setup.charging_hours_per_day * setup.charging_shares
    if setup.fixed_charges_kwh is not None:
        charge_per_segment_kwh = charge_per_segment_kwh + setup.fixed_charges_kwh

    storage_after_previous_segment_kwh = 0.0  # Speicher startet leer
    for day_index in setup.simulation_order:
        for segment_index in range(number_of_segments):
            # Ladung dieses Segments (Nacht- bzw. feste Zwischenladung)
            charge_kwh = charge_per_segment_kwh[segment_index]
            # Speicher nach dem Laden, aber höchstens bis zur Kapazität
            storage_at_segment_start_kwh = min(
                setup.capacity_kwh, storage_after_previous_segment_kwh + charge_kwh
            )
            # Energiebedarf dieses Segments (Anteil am Tagesbedarf)
            segment_demand_kwh = demand_kwh[day_index] * setup.demand_shares[segment_index]
            # Fehlende Energie, falls der Speicher den Bedarf nicht deckt
            deficit_kwh = max(0.0, segment_demand_kwh - storage_at_segment_start_kwh)
            # Rest nach der Fahrt (nach einem Defizit ist der Speicher leer)
            storage_after_previous_segment_kwh = max(
                0.0, storage_at_segment_start_kwh - segment_demand_kwh
            )

            # Zustand dieses Segments in den Tabellen festhalten
            storage_at_segment_start_table[day_index, segment_index] = (
                storage_at_segment_start_kwh
            )
            deficit_table[day_index, segment_index] = deficit_kwh
            storage_at_segment_end_table[day_index, segment_index] = (
                storage_after_previous_segment_kwh
            )

    first_segment = 0
    last_segment = -1
    return StorageSimulation(
        start_storage_kwh=storage_at_segment_start_table[:, first_segment].copy(),
        deficit_kwh=deficit_table.sum(axis=1),  # Tagesdefizit = Summe über die Segmente
        end_storage_kwh=storage_at_segment_end_table[:, last_segment].copy(),
        order=setup.simulation_order,
        segment_start_storage_kwh=storage_at_segment_start_table,
        segment_deficit_kwh=deficit_table,
        segment_end_storage_kwh=storage_at_segment_end_table,
    )


def _has_no_deficit(simulation: StorageSimulation) -> bool:
    """True, wenn in der Simulation kein Tagesdefizit über der Toleranz auftritt."""
    return simulation.max_deficit_kwh <= DEFICIT_TOL_KWH


def simulate_storage(
    demand_kwh,
    power_kw: float,
    params: StorageParams,
    start_index: int | None = None,
) -> StorageSimulation:
    """Simuliert den Speicher über einen Durchlauf aller Tage (mit Wrap-around).

    Die Simulation beginnt bei ``start_index`` (Standard: erster Tag mit minimalem
    Bedarf) mit leerem Speicher. Die zurückgegebenen Arrays sind in Kalenderreihenfolge.

    Eingabe: Tagesbedarf (kWh), Ladeleistung (kW), Parameter, optional Starttag.
    Rückgabe: ``StorageSimulation``.
    """
    demand = validate_inputs(demand_kwh, params)
    simulation_order = _simulation_order(demand, start_index)
    setup = _build_simulation_setup(demand, params, simulation_order)
    return _simulate(setup, power_kw)


# ---------------------------------------------------------------------------
# 5. Optimierung per Bisektion
# ---------------------------------------------------------------------------


def _infeasible_result(infeasible_days: np.ndarray) -> OptimizationResult:
    """Ergebnis „unzulässig“ ohne Suche (Leistung nan) für die übergebenen Tage."""
    return OptimizationResult(
        power_kw=float("nan"),
        feasible=False,
        infeasible_days=infeasible_days,
        iterations=0,
        converged=False,
    )


def _power_needed_if_every_segment_charges_from_empty_kw(setup: _SimulationSetup) -> float:
    """Leistung, bei der jedes Segment mit Bedarf aus leerem Speicher seinen Bedarf lädt.

    Formel: ``max(demand) * max(demand_share / charging_share) / h`` über alle Segmente
    mit Bedarf. Diese Leistung reicht sicher, solange kein Segmentbedarf die Kapazität
    übersteigt. Voraussetzung: jedes Segment mit Bedarf hat einen Ladeanteil > 0.
    """
    segment_has_demand = setup.demand_shares > 0
    demand_share_per_charging_share = (
        setup.demand_shares[segment_has_demand] / setup.charging_shares[segment_has_demand]
    )
    return (
        float(np.max(setup.demand_kwh))
        * float(np.max(demand_share_per_charging_share))
        / setup.charging_hours_per_day
    )


def _initial_power_interval(setup: _SimulationSetup) -> tuple[float, float]:
    """Startintervall (untere, obere Leistung in kW) für die Bisektion.

    Ohne feste Ladung:
      untere Grenze = mittlerer Tagesbedarf / h (Energiebilanz, notwendig),
      obere Grenze  = Leistung, bei der jedes Segment aus leerem Speicher reicht.
    Mit fester Ladung:
      untere Grenze = 0,
      obere Grenze  = C / (h * Ladeanteil Nacht): Die Nachtladung füllt den Speicher von
      leer; mehr Leistung ändert nichts, weil der Speicher bei C sättigt. Hat zusätzlich
      jedes Segment mit Bedarf selbst einen Ladeanteil > 0, wird die kleinere der beiden
      oberen Schranken genommen.
    """
    hours = setup.charging_hours_per_day

    if setup.fixed_charges_kwh is None:
        lower_power_kw = float(np.mean(setup.demand_kwh)) / hours
        upper_power_kw = _power_needed_if_every_segment_charges_from_empty_kw(setup)
        return lower_power_kw, upper_power_kw

    lower_power_kw = 0.0
    upper_power_kw = setup.capacity_kwh / (hours * setup.charging_shares[0])
    segment_has_demand = setup.demand_shares > 0
    every_demand_segment_charges_itself = np.all(setup.charging_shares[segment_has_demand] > 0)
    if every_demand_segment_charges_itself:
        upper_power_kw = min(
            upper_power_kw, _power_needed_if_every_segment_charges_from_empty_kw(setup)
        )
    return lower_power_kw, upper_power_kw


def _bisect_power(
    setup: _SimulationSetup,
    lower_power_kw: float,
    upper_power_kw: float,
    simulation_at_upper_power: StorageSimulation,
    infeasible_days: np.ndarray,
    tol_kw: float,
    max_iter: int,
) -> OptimizationResult:
    """Halbiert das Intervall, bis es kleiner als ``tol_kw`` ist (oder ``max_iter`` erreicht).

    Voraussetzung: bei ``lower_power_kw`` gibt es ein Defizit, bei ``upper_power_kw``
    nicht. In jedem Schritt wird die Mitte simuliert: Ohne Defizit wird sie die neue obere
    Grenze, sonst die neue untere. Rückgabe: Ergebnis mit der oberen (zulässigen) Grenze
    als Leistung und dem Verlauf der Intervallgrenzen.
    """
    bracket_history: list[tuple[float, float]] = [(lower_power_kw, upper_power_kw)]
    iterations = 0
    while upper_power_kw - lower_power_kw >= tol_kw and iterations < max_iter:
        middle_power_kw = 0.5 * (lower_power_kw + upper_power_kw)
        simulation_at_middle_power = _simulate(setup, middle_power_kw)
        if _has_no_deficit(simulation_at_middle_power):
            upper_power_kw = middle_power_kw
            simulation_at_upper_power = simulation_at_middle_power
        else:
            lower_power_kw = middle_power_kw
        iterations += 1
        bracket_history.append((lower_power_kw, upper_power_kw))
    return OptimizationResult(
        power_kw=upper_power_kw,
        feasible=True,
        infeasible_days=infeasible_days,
        iterations=iterations,
        converged=upper_power_kw - lower_power_kw < tol_kw,
        bracket_history_kw=bracket_history,
        simulation=simulation_at_upper_power,
    )


def optimize_charging_power(
    demand_kwh,
    params: StorageParams,
    tol_kw: float = 1e-6,
    max_iter: int = 200,
) -> OptimizationResult:
    """Findet per Bisektion die kleinste konstante Leistung (kW) ohne Defizit.

    Ablauf:
      1. Tage prüfen, deren Segmentbedarf die Kapazität übersteigt. Gibt es welche,
         ist das Ergebnis unzulässig (``power_kw = nan``), ohne Suche.
      2. Startintervall bestimmen (siehe ``_initial_power_interval``).
      3. Ist schon die untere Grenze zulässig, wird sie zurückgegeben.
      4. Ist die obere Grenze nicht zulässig (nur mit festen Zwischenladungen möglich),
         ist das Ergebnis unzulässig; ``infeasible_days`` enthält die Tage mit Defizit.
      5. Sonst Intervall halbieren, bis es kleiner als ``tol_kw`` ist, und die obere
         (zulässige) Grenze zurückgeben.

    Eingabe: Tagesbedarf (kWh), Parameter, Toleranz (kW), maximale Schrittzahl.
    Rückgabe: ``OptimizationResult``.
    """
    demand = validate_inputs(demand_kwh, params)

    # Schritt 1: Tage, die mit keiner Leistung deckbar sind
    infeasible_days = _infeasible_days(
        demand, params.demand_shares_array, params.total_capacity_kwh
    )
    if infeasible_days.size:
        return _infeasible_result(infeasible_days)

    setup = _build_simulation_setup(demand, params, _simulation_order(demand))

    # Schritt 2: Suchintervall
    lower_power_kw, upper_power_kw = _initial_power_interval(setup)
    bracket_history: list[tuple[float, float]] = [(lower_power_kw, upper_power_kw)]

    # Schritt 3: untere Grenze reicht schon
    simulation_at_lower_power = _simulate(setup, lower_power_kw)
    if _has_no_deficit(simulation_at_lower_power):
        return OptimizationResult(
            power_kw=lower_power_kw,
            feasible=True,
            infeasible_days=infeasible_days,
            iterations=1,
            converged=True,
            bracket_history_kw=bracket_history,
            simulation=simulation_at_lower_power,
        )

    # Schritt 4: obere Grenze reicht nicht (feste Ladung + Übertrag decken Zwischensegmente nicht)
    simulation_at_upper_power = _simulate(setup, upper_power_kw)
    if not _has_no_deficit(simulation_at_upper_power):
        days_with_deficit = np.flatnonzero(simulation_at_upper_power.deficit_kwh > DEFICIT_TOL_KWH)
        return OptimizationResult(
            power_kw=float("nan"),
            feasible=False,
            infeasible_days=days_with_deficit,
            iterations=0,
            converged=False,
            bracket_history_kw=bracket_history,
            simulation=simulation_at_upper_power,
        )

    # Schritt 5: Bisektion
    return _bisect_power(
        setup,
        lower_power_kw,
        upper_power_kw,
        simulation_at_upper_power,
        infeasible_days,
        tol_kw,
        max_iter,
    )


# ---------------------------------------------------------------------------
# 6. Alte, einfache Iteration (nur zum Vergleich)
# ---------------------------------------------------------------------------


def optimize_charging_power_iterative(
    demand_kwh,
    params: StorageParams,
    max_iter: int = 1000,
) -> OptimizationResult:
    """Einfache Iteration aus der ursprünglichen Vorlage, zum Vergleich beibehalten.

    Start bei ``P = mean(demand) / h``, der Reihe nach simulieren; hat ein Segment
    ein Defizit, wird ``P`` um das Defizit des ERSTEN Defizit-Segments (erster Tag
    in Simulationsreihenfolge, dort erstes Segment) geteilt durch ``h`` erhöht
    (Regel der Vorlage, nicht durch ``h * charging_shares[j]``) und wiederholt.

    Sie überschießt: Eine höhere Leistung lädt auch alle vorangehenden Tage mit,
    daher wird das Defizit des ersten Defizittages überkompensiert. Beispiel: Bedarf
    10, 100, 10, 10, 10 mit h = 1 und ausreichender Kapazität (Start am ersten
    Minimum, Tag 0): Die erste Iterierte mean/h = 28 kW lässt an Tag 1 ein Defizit
    von 54 zurück, die Regel springt auf 82 kW, das Minimum liegt aber bei 55 kW
    (Tag 0 lädt bereits für Tag 1). Die Leistung sinkt nie, der Überschuss wird daher
    nicht korrigiert. Für das Minimum ``optimize_charging_power`` verwenden.

    Feste Zwischenladungen (``fixed_charges_kwh``) werden nicht unterstützt (``ValueError``);
    die Regel der Vorlage passt nicht zu leistungsunabhängiger Ladung.

    Eingabe: Tagesbedarf (kWh), Parameter, maximale Iterationszahl.
    Rückgabe: ``OptimizationResult`` (mit ``power_history_kw``).
    """
    if params.has_fixed_charges:
        raise ValueError(
            "optimize_charging_power_iterative does not support fixed_charges_kwh; "
            "use optimize_charging_power"
        )
    demand = validate_inputs(demand_kwh, params)
    infeasible_days = _infeasible_days(
        demand, params.demand_shares_array, params.total_capacity_kwh
    )
    if infeasible_days.size:
        return _infeasible_result(infeasible_days)

    simulation_order = _simulation_order(demand)
    setup = _build_simulation_setup(demand, params, simulation_order)
    hours = setup.charging_hours_per_day

    power_kw = float(np.mean(demand)) / hours
    power_history_kw: list[float] = []
    converged = False
    simulation = _simulate(setup, power_kw)  # Startwert (falls max_iter = 0)
    iterations = 0
    while iterations < max_iter:
        simulation = _simulate(setup, power_kw)
        power_history_kw.append(power_kw)
        iterations += 1

        # Defizite in Simulationsreihenfolge, Form (number_of_days, number_of_segments)
        deficit_in_simulation_order = simulation.segment_deficit_kwh[simulation_order]
        # Positionen (Tag, Segment) mit Defizit, zeilenweise, also zuerst nach Tag sortiert
        positions_with_deficit = np.argwhere(deficit_in_simulation_order > DEFICIT_TOL_KWH)
        if positions_with_deficit.size == 0:
            converged = True
            break

        # Leistung um das Defizit des ersten Defizit-Segments (geteilt durch h) erhöhen
        first_deficit_position = tuple(positions_with_deficit[0])
        first_deficit_kwh = float(deficit_in_simulation_order[first_deficit_position])
        power_kw += first_deficit_kwh / hours
    return OptimizationResult(
        power_kw=power_kw,
        feasible=True,
        infeasible_days=infeasible_days,
        iterations=iterations,
        converged=converged,
        power_history_kw=power_history_kw,
        simulation=simulation,
    )
