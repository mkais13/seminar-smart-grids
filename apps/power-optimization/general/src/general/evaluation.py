"""Monte-Carlo-Auswertung einer Auslegungsleistung gegen gezogene Tagesbedarfe.

WAS MACHT DIESES MODUL?
=======================
Der Auslegungswert kommt aus ``optimize_charging_power`` für EINEN Bedarfswert pro Tag
(z. B. ein Quantil). ``evaluate_design`` prüft, wie sich ein solcher Entwurf bei
zufälligem Bedarf verhält: Es simuliert ``n_years`` synthetische Jahre mit dem
Segmentspeichermodell von ``general.optimization`` (leerer Speicher zu Beginn). Je
Segment gilt dieselbe Regel wie dort::

    Speicher am Start = min(C, Rest des Vorsegments + P * h * charging_shares[j] + fixed[j])
    Defizit           = max(0, Tagesbedarf * demand_shares[j] - Speicher am Start)
    Rest              = max(0, Speicher am Start - Tagesbedarf * demand_shares[j])

(``fixed`` ist optional.) Das Tagesdefizit ist die Summe über die Segmente.

Zur Beschleunigung werden alle synthetischen Jahre gleichzeitig gerechnet: Jede Größe
(Bedarf, Speicher, Defizit) ist ein Array der Länge ``n_years`` (ein Eintrag pro Jahr).
Geschleift wird nur über Tage und Segmente.

Vereinfachung: Für jeden Tag und jedes synthetische Jahr wird ein Bedarf unabhängig
aus den Evaluationssamples dieses Kalenderdatums gezogen. Korrelationen zwischen
Tagen (Wetterperioden, flottenweite Effekte) werden ignoriert; dadurch wird die
Wahrscheinlichkeit aufeinanderfolgender Tage mit hohem Bedarf tendenziell unterschätzt.
"""

from __future__ import annotations

import numpy as np

from general.optimization import DEFICIT_TOL_KWH, StorageParams, _simulation_order, _validate_shares


def _validate_evaluation_inputs(
    power_kw: float, samples: np.ndarray, number_of_years: int
) -> None:
    """Prüft Leistung, Bedarfssamples und Jahreszahl (wirft ``ValueError``)."""
    if samples.ndim != 2 or samples.shape[0] < 1 or samples.shape[1] < 1:
        raise ValueError("eval_samples must be 2-D (n_days, n_samples)")
    if not np.all(np.isfinite(samples)) or np.any(samples < 0):
        raise ValueError("eval_samples must be finite and >= 0")
    if number_of_years < 1:
        raise ValueError("n_years must be >= 1")
    if not (np.isfinite(power_kw) and power_kw >= 0):
        raise ValueError("power_kw must be finite and >= 0")


def evaluate_design(
    power_kw: float,
    params: StorageParams,
    eval_samples,
    n_years: int = 1000,
    rng_seed: int = 0,
) -> dict:
    """Simuliert ``n_years`` synthetische Jahre mit zufälligem Bedarf und zählt Defizite.

    ``eval_samples`` hat die Form (n_days, n_samples) in Kalenderreihenfolge; jeder Tag
    eines synthetischen Jahres zieht einen der ``n_samples`` Werte dieses Datums
    (gleichverteilt, unabhängig). Die Simulation beginnt am Tag mit minimalem Median-Bedarf
    mit leerem Speicher. Derselbe ``rng_seed`` liefert für jede Auslegung dieselben
    Ziehungen (gemeinsame Zufallszahlen, *common random numbers*), wodurch die
    Auslegungen vergleichbar sind.

    Rückgabe als Dict mit: ``share_years_with_deficit`` (Anteil der Jahre mit mindestens
    einem Defizittag), ``mean_deficit_days`` (je Jahr), ``p95_deficit_days``,
    ``mean_unserved_kwh`` (je Jahr), ``max_deficit_kwh`` (größtes Tagesdefizit).
    """
    samples = np.asarray(eval_samples, dtype=float)
    _validate_evaluation_inputs(power_kw, samples, n_years)
    _validate_shares(params)

    number_of_days, number_of_samples = samples.shape
    number_of_years = n_years
    capacity_kwh = params.total_capacity_kwh
    charging_shares = params.charging_shares_array
    demand_shares = params.demand_shares_array
    fixed_charges_kwh = params.fixed_charges_array if params.has_fixed_charges else None
    total_night_charge_kwh = power_kw * params.effective_hours  # P * h
    simulation_order = _simulation_order(np.median(samples, axis=1))

    # Zufällige Ziehung: Für jeden Tag und jedes Jahr der Index eines Bedarfswerts.
    # Form (number_of_days, number_of_years), Werte in [0, number_of_samples).
    random_generator = np.random.default_rng(rng_seed)
    sample_index_per_day_and_year = random_generator.integers(
        0, number_of_samples, size=(number_of_days, number_of_years)
    )

    # Alle folgenden Arrays haben die Form (number_of_years,): ein Wert je synthetischem Jahr
    storage_after_previous_segment_kwh = np.zeros(number_of_years)  # Speicher startet leer
    number_of_deficit_days_per_year = np.zeros(number_of_years)
    unserved_energy_per_year_kwh = np.zeros(number_of_years)
    max_daily_deficit_kwh = 0.0

    for day_index in simulation_order:
        # Bedarf dieses Kalendertags in jedem synthetischen Jahr, Form (number_of_years,)
        daily_demand_kwh = samples[day_index, sample_index_per_day_and_year[day_index]]
        daily_deficit_kwh = np.zeros(number_of_years)  # Summe der Segmentdefizite

        for segment_index in range(charging_shares.size):
            # Ladung dieses Segments (Nacht- bzw. feste Zwischenladung)
            charge_kwh = total_night_charge_kwh * charging_shares[segment_index]
            if fixed_charges_kwh is not None:
                charge_kwh = charge_kwh + fixed_charges_kwh[segment_index]
            # Speicher nach dem Laden, aber höchstens bis zur Kapazität
            storage_at_segment_start_kwh = np.minimum(
                capacity_kwh, storage_after_previous_segment_kwh + charge_kwh
            )
            # Energiebedarf dieses Segments (Anteil am Tagesbedarf)
            segment_demand_kwh = daily_demand_kwh * demand_shares[segment_index]
            # Fehlende Energie des Segments zum Tagesdefizit addieren
            daily_deficit_kwh += np.maximum(0.0, segment_demand_kwh - storage_at_segment_start_kwh)
            # Rest nach der Fahrt (nach einem Defizit ist der Speicher leer)
            storage_after_previous_segment_kwh = np.maximum(
                0.0, storage_at_segment_start_kwh - segment_demand_kwh
            )

        # Tagesbilanz je Jahr aufsummieren
        number_of_deficit_days_per_year += daily_deficit_kwh > DEFICIT_TOL_KWH
        unserved_energy_per_year_kwh += daily_deficit_kwh
        max_daily_deficit_kwh = max(max_daily_deficit_kwh, float(daily_deficit_kwh.max()))

    return {
        "share_years_with_deficit": float(np.mean(number_of_deficit_days_per_year > 0)),
        "mean_deficit_days": float(number_of_deficit_days_per_year.mean()),
        "p95_deficit_days": float(np.percentile(number_of_deficit_days_per_year, 95)),
        "mean_unserved_kwh": float(unserved_energy_per_year_kwh.mean()),
        "max_deficit_kwh": max_daily_deficit_kwh,
    }
