"""Kleinste Nachtladeleistung eines Busdepot-Speichers, die jeden Tag abdeckt.

Einheiten: Energie in kWh, Leistung in kW, Zeit in h.

MODELL
======
Ein Bus hat einen Speicher mit Kapazität ``C``. Er wird jede Nacht ``night_hours`` Stunden
lang mit der konstanten Leistung ``P`` geladen (diese Leistung wird gesucht). Zusätzlich
gibt es ``intermediate_count`` Zwischenladungen am Depot mit fester Leistung und fester
Dauer, also mit fester Energie ``intermediate_power_kw * intermediate_hours``.

Der Tag wird dazu in ``k = 1 + intermediate_count`` Segmente mit gleichem Bedarfsanteil
``1/k`` geteilt. Jedes Segment lädt zuerst und fährt dann. Segment 0 wird mit der
Nachtladung ``P * night_hours`` geladen, jedes weitere Segment mit der festen
Zwischenladung.

DIE KERNREGEL (je Segment j an Tag t)::

    Speicher am Start = min(C, Rest des Vorsegments + Ladung[j])
    Segmentbedarf     = Bedarf[t] / k
    Defizit           = max(0, Segmentbedarf - Speicher am Start)
    Rest              = max(0, Speicher am Start - Segmentbedarf)

Das Tagesdefizit ist die Summe der Segmentdefizite. Simuliert wird ein Durchlauf über das
Jahr mit leerem Anfangsspeicher, beginnend beim Tag mit dem kleinsten Bedarf, danach mit
Wrap-around (nach dem letzten Tag kommt wieder der erste).

KLEINES RECHENBEISPIEL (ein Tag, eine Zwischenladung, k = 2)
-----------------------------------------------------------
Kapazität 30 kWh, Nachtladung ``P * night_hours = 20`` kWh, feste Zwischenladung 10 kWh,
Tagesbedarf 24 kWh (Segmentbedarf 12 kWh), Speicher zu Beginn leer::

    Segment 0: Start = min(30, 0 + 20) = 20   Bedarf 12   Defizit 0   Rest = 8
    Segment 1: Start = min(30, 8 + 10) = 18   Bedarf 12   Defizit 0   Rest = 6

Kein Defizit, also reicht ``P`` für diesen Tag. Der Rest (6 kWh) geht in den nächsten Tag.

BISEKTION (``optimize_night_power``)
------------------------------------
Mehr Nachtleistung hilft immer oder schadet zumindest nie (der Startspeicher wird nie
kleiner). Gesucht ist die kleinste Leistung ohne Defizit; das Suchintervall ist
[0, C / night_hours]. Bei der oberen Grenze füllt die Nachtladung den Speicher von leer
vollständig; mehr Leistung ändert nichts mehr, weil der Speicher bei ``C`` sättigt.
Hat die Simulation bei der oberen Grenze noch ein Defizit, reichen Übertrag und feste
Zwischenladung nicht, und das Ergebnis ist unzulässig (``power_kw = nan``).

Ist ein Segmentbedarf größer als ``C``, kann ihn keine Leistung decken. Solche Tage werden
vorab in ``infeasible_days`` gemeldet (Kalenderindizes).

ARRAY-KONVENTION
----------------
Alle zurückgegebenen Arrays sind in Kalenderreihenfolge: Index ``i`` gehört zu
``demand_kwh[i]``. ``StorageSimulation.order`` gibt die Reihenfolge an, in der die Tage
simuliert wurden.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

HOURS_PER_DAY = 24
DEFICIT_TOLERANCE_KWH = 1e-9
MAX_BISECTION_STEPS = 200


# ---------------------------------------------------------------------------
# 1. Parameter und Ergebnisse
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DepotParams:
    """Eingabeparameter des Depotmodells (Speicher, Nachtladung, Zwischenladungen)."""

    capacity_kwh: float
    night_hours: float  # Dauer der Nachtladung in h, 0 < night_hours <= 24
    intermediate_count: int = 0  # Zahl der Zwischenladungen pro Tag
    intermediate_hours: float = 0.0  # Dauer je Zwischenladung in h (nur bei count > 0)
    intermediate_power_kw: float = 150.0  # feste Leistung der Zwischenladung (Depotlader)

    def __post_init__(self) -> None:
        """Prüft die Parameter und wirft bei Fehlern ``ValueError``."""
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
        """Anzahl der Segmente pro Tag: Nachtsegment plus eine je Zwischenladung."""
        return 1 + int(self.intermediate_count)

    def segment_charges_kwh(self, night_power_kw: float) -> np.ndarray:
        """Ladeenergie je Segment: zuerst die Nachtladung, dann die festen Zwischenladungen."""
        intermediate_energy_kwh = self.intermediate_power_kw * self.intermediate_hours
        night_energy_kwh = night_power_kw * self.night_hours
        number_of_intermediate_charges = self.number_of_segments - 1
        return np.array([night_energy_kwh] + [intermediate_energy_kwh] * number_of_intermediate_charges)


@dataclass(frozen=True)
class StorageSimulation:
    """Ergebnis einer Speichersimulation (alle Arrays in Kalenderreihenfolge)."""

    order: np.ndarray  # Tagesindizes in Simulationsreihenfolge
    # Arrays je Segment, Form (Tage, Segmente)
    segment_start_storage_kwh: np.ndarray  # Speicher nach dem Laden, vor der Fahrt
    segment_deficit_kwh: np.ndarray  # fehlende Energie des Segments
    segment_end_storage_kwh: np.ndarray  # Speicher nach der Fahrt

    @property
    def deficit_kwh(self) -> np.ndarray:
        """Tagesdefizit: Summe der Segmentdefizite."""
        return self.segment_deficit_kwh.sum(axis=1)

    @property
    def max_deficit_kwh(self) -> float:
        """Größtes Tagesdefizit über alle Tage."""
        return float(np.max(self.deficit_kwh))


@dataclass(frozen=True)
class OptimizationResult:
    """Ergebnis der Leistungsoptimierung."""

    power_kw: float  # kleinste Nachtleistung ohne Defizit (nan, wenn unzulässig)
    feasible: bool
    # Kalenderindizes der Tage, die nicht deckbar sind (Segmentbedarf > C, oder Defizit
    # bei der oberen Leistungsgrenze); leer, wenn zulässig
    infeasible_days: np.ndarray


# ---------------------------------------------------------------------------
# 2. Speichersimulation
# ---------------------------------------------------------------------------


def check_demand(demand_kwh) -> np.ndarray:
    """Prüft den Tagesbedarf (wirft ``ValueError``) und gibt ihn als 1-D-Float-Array zurück."""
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
    """Reihenfolge der Simulation: Rotation der Kalendertage ab dem Tag mit kleinstem Bedarf.

    Beispiel: Bedarf ``[30, 10, 50, 20]`` ergibt ``[1, 2, 3, 0]``.
    """
    first_day = int(np.argmin(demand_kwh))
    return np.roll(np.arange(demand_kwh.size), -first_day)


def _simulate(demand: np.ndarray, night_power_kw: float, params: DepotParams) -> StorageSimulation:
    """Rechnet den Speicher für eine feste Nachtleistung Tag für Tag, Segment für Segment."""
    number_of_days = demand.size
    number_of_segments = params.number_of_segments
    charges_kwh = params.segment_charges_kwh(night_power_kw)
    segment_share_of_demand = 1.0 / number_of_segments  # gleiche Bedarfsanteile
    order = simulation_order(demand)

    # Ergebnis-Tabellen: eine Zeile pro Kalendertag, eine Spalte pro Segment
    start_storage = np.empty((number_of_days, number_of_segments))
    deficit = np.empty((number_of_days, number_of_segments))
    end_storage = np.empty((number_of_days, number_of_segments))

    storage_kwh = 0.0  # Speicher startet leer
    for day in order:
        for segment in range(number_of_segments):
            # Speicher nach dem Laden, aber höchstens bis zur Kapazität
            storage_after_charging_kwh = min(
                params.capacity_kwh, storage_kwh + charges_kwh[segment]
            )
            segment_demand_kwh = demand[day] * segment_share_of_demand
            # Fehlende Energie, falls der Speicher den Bedarf nicht deckt
            deficit_kwh = max(0.0, segment_demand_kwh - storage_after_charging_kwh)
            # Rest nach der Fahrt (nach einem Defizit ist der Speicher leer)
            storage_kwh = max(0.0, storage_after_charging_kwh - segment_demand_kwh)

            start_storage[day, segment] = storage_after_charging_kwh
            deficit[day, segment] = deficit_kwh
            end_storage[day, segment] = storage_kwh
    return StorageSimulation(order, start_storage, deficit, end_storage)


def simulate_storage(demand_kwh, night_power_kw: float, params: DepotParams) -> StorageSimulation:
    """Simuliert den Speicher über einen Durchlauf aller Tage (siehe Modulbeschreibung).

    Eingabe: Tagesbedarf (kWh), Nachtleistung (kW), Parameter.
    Rückgabe: ``StorageSimulation``.
    """
    return _simulate(check_demand(demand_kwh), night_power_kw, params)


def _has_deficit(demand: np.ndarray, night_power_kw: float, params: DepotParams) -> bool:
    """True, wenn bei dieser Nachtleistung an irgendeinem Tag ein Defizit auftritt."""
    return _simulate(demand, night_power_kw, params).max_deficit_kwh > DEFICIT_TOLERANCE_KWH


# ---------------------------------------------------------------------------
# 3. Optimierung per Bisektion
# ---------------------------------------------------------------------------


def optimize_night_power(
    demand_kwh, params: DepotParams, tolerance_kw: float = 1e-6
) -> OptimizationResult:
    """Findet per Bisektion die kleinste Nachtleistung (kW) ohne Defizit.

    Ablauf:
      1. Tage prüfen, deren Segmentbedarf die Kapazität übersteigt. Gibt es welche,
         ist das Ergebnis unzulässig, ohne Suche.
      2. Suchintervall bestimmen: [0, C / night_hours].
      3. Reicht schon die untere Grenze (Leistung 0), wird 0 zurückgegeben.
      4. Bleibt bei der oberen Grenze ein Defizit, ist das Ergebnis unzulässig;
         ``infeasible_days`` enthält dann die Tage mit Defizit.
      5. Sonst das Intervall halbieren, bis es kleiner als ``tolerance_kw`` ist, und die
         obere (zulässige) Grenze zurückgeben.

    Eingabe: Tagesbedarf (kWh), Parameter, Toleranz (kW).
    Rückgabe: ``OptimizationResult``.
    """
    demand = check_demand(demand_kwh)

    # Schritt 1: Tage, die mit keiner Leistung deckbar sind
    segment_demand_kwh = demand * (1.0 / params.number_of_segments)
    capacity_with_tolerance_kwh = params.capacity_kwh + DEFICIT_TOLERANCE_KWH
    days_above_capacity = np.flatnonzero(segment_demand_kwh > capacity_with_tolerance_kwh)
    if days_above_capacity.size:
        return OptimizationResult(float("nan"), False, days_above_capacity)

    # Schritt 2: Suchintervall
    lower_power_kw = 0.0
    upper_power_kw = params.capacity_kwh / params.night_hours

    # Schritt 3: untere Grenze reicht schon
    if not _has_deficit(demand, lower_power_kw, params):
        return OptimizationResult(lower_power_kw, True, np.array([], dtype=int))

    # Schritt 4: obere Grenze reicht nicht
    simulation_at_upper_power = _simulate(demand, upper_power_kw, params)
    if simulation_at_upper_power.max_deficit_kwh > DEFICIT_TOLERANCE_KWH:
        daily_deficit_kwh = simulation_at_upper_power.deficit_kwh
        days_with_deficit = np.flatnonzero(daily_deficit_kwh > DEFICIT_TOLERANCE_KWH)
        return OptimizationResult(float("nan"), False, days_with_deficit)

    # Schritt 5: Bisektion; bei der unteren Grenze gibt es Defizit, bei der oberen nicht
    for _ in range(MAX_BISECTION_STEPS):
        if upper_power_kw - lower_power_kw < tolerance_kw:
            break
        middle_power_kw = 0.5 * (lower_power_kw + upper_power_kw)
        if _has_deficit(demand, middle_power_kw, params):
            lower_power_kw = middle_power_kw
        else:
            upper_power_kw = middle_power_kw
    return OptimizationResult(upper_power_kw, True, np.array([], dtype=int))
