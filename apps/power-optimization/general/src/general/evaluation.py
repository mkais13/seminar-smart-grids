"""Monte-Carlo-Auswertung einer Auslegungsleistung gegen gezogene Tagesbedarfe.

Die Auslegungsleistung kommt aus ``optimize_night_power`` für EINEN Bedarfswert pro Tag
(z. B. ein Quantil). ``evaluate_design`` prüft, wie sich dieser Entwurf bei zufälligem
Bedarf verhält: Es simuliert ``n_years`` synthetische Jahre mit dem Depotmodell aus
``general.optimization`` (gleiche Regel je Segment).

Vorlaufjahr: Jedes Jahr wird zweimal hintereinander mit demselben Bedarf gerechnet, gezählt
wird nur der zweite Durchlauf. Der Speicher hat dadurch zu Beginn einen Stand aus dem
laufenden Betrieb. Mit leerem Speicher würde ein hoher Bedarf am ersten Tag als Defizit
zählen, das es im Betrieb nicht gibt (777 kWh, 1 x 1 h: 9 statt 0.1 % der Jahre).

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

from general.optimization import DEFICIT_TOLERANCE_KWH, DepotParams, simulation_order


def evaluate_design(
    night_power_kw: float,
    params: DepotParams,
    eval_samples,
    n_years: int = 1000,
    rng_seed: int = 0,
    warm_up: bool = True,
) -> dict:
    """Simuliert ``n_years`` synthetische Jahre mit zufälligem Bedarf und zählt Defizite.

    ``eval_samples`` hat die Form (n_days, n_samples) in Kalenderreihenfolge; jeder Tag
    eines synthetischen Jahres zieht einen der ``n_samples`` Werte dieses Datums
    (gleichverteilt, unabhängig). Die Simulation beginnt am Tag mit minimalem Median-Bedarf;
    mit ``warm_up`` geht ein ungezähltes Vorlaufjahr voraus, sonst ist der Speicher leer.
    Derselbe ``rng_seed`` liefert für jede Auslegung dieselben Ziehungen (gemeinsame Zufallszahlen, *common random numbers*), wodurch die
    Auslegungen vergleichbar sind.

    Rückgabe als Dict mit: ``share_years_with_deficit`` (Anteil der Jahre mit mindestens
    einem Defizittag), ``mean_deficit_days`` (je Jahr), ``p95_deficit_days``,
    ``mean_unserved_kwh`` (je Jahr), ``max_deficit_kwh`` (größtes Tagesdefizit).
    """
    samples = np.asarray(eval_samples, dtype=float)
    if samples.ndim != 2 or samples.shape[0] < 1 or samples.shape[1] < 1:
        raise ValueError("eval_samples must be 2-D (n_days, n_samples)")
    if not np.all(np.isfinite(samples)) or np.any(samples < 0):
        raise ValueError("eval_samples must be finite and >= 0")
    if n_years < 1:
        raise ValueError("n_years must be >= 1")
    if not (np.isfinite(night_power_kw) and night_power_kw >= 0):
        raise ValueError("night_power_kw must be finite and >= 0")

    number_of_days, number_of_samples = samples.shape
    charges_kwh = params.segment_charges_kwh(night_power_kw)
    segment_share_of_demand = 1.0 / params.number_of_segments
    order = simulation_order(np.median(samples, axis=1))

    # Zufällige Ziehung: für jeden Tag und jedes Jahr der Index eines Bedarfswerts,
    # Form (number_of_days, n_years), Werte in [0, number_of_samples)
    random_generator = np.random.default_rng(rng_seed)
    sample_index = random_generator.integers(0, number_of_samples, size=(number_of_days, n_years))

    # Alle folgenden Arrays haben die Form (n_years,): ein Wert je synthetischem Jahr
    storage_kwh = np.zeros(n_years)  # leer, mit warm_up nur vor dem Vorlaufjahr
    deficit_days_per_year = np.zeros(n_years)
    unserved_kwh_per_year = np.zeros(n_years)
    max_daily_deficit_kwh = 0.0

    # Durchlauf 0 = Vorlaufjahr (nicht gezählt), Durchlauf 1 = gezähltes Jahr
    passes = [False, True] if warm_up else [True]
    for counted, day in ((counted, day) for counted in passes for day in order):
        daily_demand_kwh = samples[day, sample_index[day]]
        daily_deficit_kwh = np.zeros(n_years)  # Summe der Segmentdefizite

        for segment in range(params.number_of_segments):
            storage_after_charging_kwh = np.minimum(
                params.capacity_kwh, storage_kwh + charges_kwh[segment]
            )
            segment_demand_kwh = daily_demand_kwh * segment_share_of_demand
            daily_deficit_kwh += np.maximum(0.0, segment_demand_kwh - storage_after_charging_kwh)
            storage_kwh = np.maximum(0.0, storage_after_charging_kwh - segment_demand_kwh)

        if not counted:
            continue
        # Tagesbilanz je Jahr aufsummieren
        deficit_days_per_year += daily_deficit_kwh > DEFICIT_TOLERANCE_KWH
        unserved_kwh_per_year += daily_deficit_kwh
        max_daily_deficit_kwh = max(max_daily_deficit_kwh, float(daily_deficit_kwh.max()))

    return {
        "share_years_with_deficit": float(np.mean(deficit_days_per_year > 0)),
        "mean_deficit_days": float(deficit_days_per_year.mean()),
        "p95_deficit_days": float(np.percentile(deficit_days_per_year, 95)),
        "mean_unserved_kwh": float(unserved_kwh_per_year.mean()),
        "max_deficit_kwh": max_daily_deficit_kwh,
    }
