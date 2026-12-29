"""Auslegung der Nachtladeleistung eines Busdepot-Speichers (Szenarioanalyse).

Liest aus ``dataset/`` je Referenzjahr die Bedarfe aller passenden Busstage
(``bus_day_demand_<year>.csv``) und die Evaluationssamples
(``daily_demand_eval_samples_<year>.npy``), beide geschrieben von
``apps/energy-comsumption/scripts/prepare_optimization_data.py``.

Für jede Kombination aus Kapazität × Nachtstunden × Zwischenladung (Anzahl, Dauer) ×
Quantil je Fahrt gilt:

1. Es werden ``--n-years`` Zufallsjahre zusammengesetzt: je Kalendertag ein passender Busstag,
   dessen Fahrten mit dem Quantil vorhergesagt und summiert sind. Jedes Jahr wird einzeln
   optimiert (``optimize_random_years``). Die Auslegungsleistung ist der Median aller Jahre.
   Nicht machbare Jahre zählen dabei mit (keine Leistung reicht aus); ist mindestens die
   Hälfte der Jahre nicht machbar, ist die Kombination "nicht machbar".
   Auslegungsjahr ist 2010 (meiste Eistage 1991-2025); 1996 (kältestes) und 2022 (wärmstes
   Jahr) dienen nur dem Vergleich (Tabelle d).
2. Die Auslegungsleistung wird mit ``evaluate_design`` in ebenso vielen neuen Jahren geprüft
   (Monte-Carlo): Der Bedarf jeder Fahrt ist dort aus der ganzen Verteilung gezogen. Tage über
   der Speicherkapazität bleiben enthalten und erscheinen als Defizit.

Die Zwischenladung (Hamburger Referenz) hat feste Leistung (Standard 150 kW) und kommt
zusätzlich zur Nachtladung hinzu, je Bus und ohne Depotspitze.

Ergebnis: ``dataset/results.csv`` (eine Zeile je Kombination) und vier Tabellen auf der
Konsole. Laufzeit mit Standardwerten einige Minuten.

Beispiel::

    uv run --no-active --all-packages python main.py
    uv run --no-active --all-packages python main.py --capacities 777 --n-years 1000
"""

import argparse
import pathlib
import time

import numpy as np
import pandas as pd
from general import (
    DepotParams,
    draw_random_years,
    evaluate_design,
    median_power,
    optimize_random_years,
)

# <repo-root>/dataset (main.py liegt in <repo-root>/apps/power-optimization)
DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"
RESULTS_PATH = DATASET_DIR / "results.csv"

REFERENCE_YEARS = [1996, 2010, 2022]
DESIGN_YEAR = 2010  # Auslegung und Auswertung; die übrigen Jahre nur zum Vergleich
# Installierte Batteriekapazitäten realer Gelenkbusse (Herstellerangaben, abgerufen 22.12.2026):
# 534 kWh MAN Lion's City 18 E (6 Packs), 588 kWh Mercedes-Benz eCitaro G NMC3 (6 Packs),
# 712 kWh MAN Lion's City 18 E (8 Packs), 777 kWh eCitaro G NMC4 (7 Packs, Maximum).
# Vereinfachung: gerechnet wird mit der installierten, nicht der nutzbaren Kapazität.
CAPACITIES_KWH = [534.0, 588.0, 712.0, 777.0]
NIGHT_HOURS = [8]
INTERMEDIATE_COUNTS = [0, 1]
INTERMEDIATE_HOURS = [0.5, 1.0, 2.0]
INTERMEDIATE_POWER_KW = 150.0
QUANTILES = [50, 90, 95, 99]  # Prozent, je Fahrt (100 % wäre bei der Lognormalverteilung unendlich)
N_YEARS = 10_000  # Zufallsjahre der Auslegung und ebenso viele der Bewertung
DESIGN_SEED = 1  # Ziehung der Busstage; die Bewertung nutzt eigene Samples und Seed 0
EVALUATION_COLUMNS = [
    "share_years_with_deficit",
    "mean_deficit_days",
    "p95_deficit_days",
    "mean_unserved_kwh",
    "max_deficit_kwh",
]
NOT_FEASIBLE = "nicht machbar"
# Tabellen: Referenzfall für die Konsole
TABLE_NIGHT_HOURS = 8
TABLE_QUANTILE = 95


def parse_args(argv=None) -> argparse.Namespace:
    """Liest die Kommandozeilenoptionen (nur die variierten Größen) ein."""
    parser = argparse.ArgumentParser(description="Smallest night charging power without deficit.")
    parser.add_argument("--capacities", type=float, nargs="+", default=CAPACITIES_KWH)
    parser.add_argument("--night-hours", type=float, nargs="+", default=NIGHT_HOURS)
    parser.add_argument("--intermediate-count", type=int, nargs="+", default=INTERMEDIATE_COUNTS)
    parser.add_argument("--intermediate-hours", type=float, nargs="+", default=INTERMEDIATE_HOURS)
    parser.add_argument("--intermediate-power", type=float, default=INTERMEDIATE_POWER_KW)
    parser.add_argument(
        "--quantiles", type=int, nargs="+", default=QUANTILES, help="per mission, in percent"
    )
    parser.add_argument("--years", type=int, nargs="+", default=REFERENCE_YEARS)
    parser.add_argument(
        "--design-year", type=int, default=DESIGN_YEAR, help="must be one of --years"
    )
    parser.add_argument("--n-years", type=int, default=N_YEARS)
    args = parser.parse_args(argv)
    if args.design_year not in args.years:
        parser.error(f"--design-year {args.design_year} is not in --years")
    return args


def load_demand(years: list[int], quantiles: list[int]) -> tuple[dict, dict]:
    """Lädt je Jahr die Kandidaten (Quantil -> ein Array je Tag) und die Evaluationssamples."""
    candidates_by_year = {}
    eval_samples_by_year = {}
    for year in years:
        csv_path = DATASET_DIR / f"bus_day_demand_{year}.csv"
        samples_path = DATASET_DIR / f"daily_demand_eval_samples_{year}.npy"
        for path in (csv_path, samples_path):
            if not path.exists():
                raise FileNotFoundError(
                    f"{path} not found. Run apps/energy-comsumption/scripts/"
                    "prepare_optimization_data.py first."
                )
        candidates_df = pd.read_csv(csv_path)
        for quantile in quantiles:
            if f"energy_q{quantile}_kwh" not in candidates_df:
                raise ValueError(f"column energy_q{quantile}_kwh missing in {csv_path}")
        by_date = candidates_df.groupby("date", sort=True)
        candidates_by_year[year] = {
            quantile: [group.to_numpy() for _, group in by_date[f"energy_q{quantile}_kwh"]]
            for quantile in quantiles
        }
        eval_samples_by_year[year] = np.load(samples_path)
        assert by_date.ngroups == len(eval_samples_by_year[year]), "CSV/samples mismatch"
    return candidates_by_year, eval_samples_by_year


def intermediate_variants(args) -> list[tuple[int, float]]:
    """Varianten (Anzahl, Dauer in h) der Zwischenladung; bei Anzahl 0 ist die Dauer 0."""
    variants = []
    for count in args.intermediate_count:
        for hours in [0.0] if count == 0 else args.intermediate_hours:
            if (count, hours) not in variants:
                variants.append((count, hours))
    return variants


def run_combination(
    params: DepotParams, demand_by_year: dict, eval_samples, design_year: int, n_years: int
) -> dict:
    """Eine Ergebniszeile: Median je Referenzjahr; Bewertung für ``design_year``.

    ``demand_by_year`` enthält je Referenzjahr die gezogenen Zufallsjahre (Tage, n_years).
    """
    row = {}
    for year, demand_kwh in demand_by_year.items():
        powers_kw = optimize_random_years(demand_kwh, params)
        row[f"power_kw_{year}"] = median_power(powers_kw)
        if year == design_year:
            row["share_feasible_years"] = float(np.isfinite(powers_kw).mean())
    design_power_kw = row[f"power_kw_{design_year}"]
    row = {key: np.nan if np.isinf(value) else value for key, value in row.items()}
    row["feasible"] = bool(np.isfinite(design_power_kw))
    row["design_power_kw"] = row[f"power_kw_{design_year}"]
    row["design_year"] = design_year
    if row["feasible"]:
        evaluation = evaluate_design(design_power_kw, params, eval_samples, n_years)
        for column in EVALUATION_COLUMNS:
            row[column] = evaluation[column]
    return row


def run_scenarios(args) -> pd.DataFrame:
    """Führt alle Kombinationen aus; eine Ergebniszeile je Kombination."""
    candidates_by_year, eval_samples_by_year = load_demand(args.years, args.quantiles)
    rows = []
    start_time = time.time()
    for quantile in args.quantiles:
        # Gleicher Seed: jedes Quantil und jede Kombination rechnet mit denselben Busstagen
        demand_by_year = {
            year: draw_random_years(candidates_by_year[year][quantile], args.n_years, DESIGN_SEED)
            for year in args.years
        }
        for capacity in args.capacities:
            for night_hours in args.night_hours:
                for count, hours in intermediate_variants(args):
                    params = DepotParams(
                        capacity, night_hours, count, hours, args.intermediate_power
                    )
                    row = {
                        "capacity_kwh": capacity,
                        "night_hours": night_hours,
                        "intermediate_count": count,
                        "intermediate_hours": hours,
                        "quantile": quantile,
                    }
                    row.update(
                        run_combination(
                            params,
                            demand_by_year,
                            eval_samples_by_year[args.design_year],
                            args.design_year,
                            args.n_years,
                        )
                    )
                    rows.append(row)
        print(f"Quantil {quantile} % fertig ({time.time() - start_time:.0f} s)")
    sort_columns = [
        "capacity_kwh", "night_hours", "intermediate_count", "intermediate_hours", "quantile"
    ]
    return pd.DataFrame(rows).sort_values(sort_columns, ignore_index=True)


def variant_label(row: pd.Series) -> str:
    """Kurzbezeichnung der Zwischenladungsvariante einer Ergebniszeile."""
    if row["intermediate_count"] == 0:
        return "n=0"
    return f"n={row['intermediate_count']}, t={row['intermediate_hours']:g}h"


def capacity_label(row: pd.Series) -> str:
    return f"C={row['capacity_kwh']:g}"


def print_table(title: str, selection: pd.DataFrame, row_label, column_label, cell) -> None:
    """Druckt eine Tabelle aus den Zeilen ``selection``.

    ``row_label``, ``column_label`` und ``cell`` bilden je eine Ergebniszeile auf den
    Zeilentitel, den Spaltentitel bzw. den Zellentext ab. Nicht machbare Fälle zeigen
    "nicht machbar".
    """
    print(f"\n{title}")
    table = {}
    for _, row in selection.iterrows():
        text = cell(row) if row["feasible"] else NOT_FEASIBLE
        table.setdefault(row_label(row), {})[column_label(row)] = text
    print(pd.DataFrame(table).T.to_string())


def print_tables(results: pd.DataFrame, night_hours: float, years: list[int]) -> None:
    """Die vier Konsolentabellen für ``night_hours`` Nachtladung."""
    night = results[results["night_hours"] == night_hours]
    reference = night[night["quantile"] == TABLE_QUANTILE]
    print_table(
        f"(a) Auslegungsleistung [kW] / Anteil machbarer Jahre, Auslegungsjahr {int(results['design_year'].iloc[0])}, "
        f"{night_hours:g} h Nacht, q{TABLE_QUANTILE}",
        reference,
        capacity_label,
        variant_label,
        lambda row: f"{row['design_power_kw']:.1f} / {100 * row['share_feasible_years']:.1f} %",
    )
    print_table(
        f"(b) Quantil je Fahrt, {night_hours:g} h Nacht: Auslegungsleistung [kW] / "
        "Anteil Jahre mit Defizit",
        night,
        lambda row: f"{capacity_label(row)}, {variant_label(row)}",
        lambda row: f"q{int(row['quantile'])}",
        lambda row: f"{row['design_power_kw']:.1f} / {100 * row['share_years_with_deficit']:.1f} %",
    )
    print_table(
        f"(c) Defizitkennzahlen, {night_hours:g} h Nacht, q{TABLE_QUANTILE}: Defizittage je Jahr / "
        "Anteil Jahre mit Defizit / ungedeckte kWh je Jahr",
        reference,
        capacity_label,
        variant_label,
        lambda row: (
            f"{row['mean_deficit_days']:.3f} / {row['share_years_with_deficit']:.4f} / "
            f"{row['mean_unserved_kwh']:.1f}"
        ),
    )
    print(
        f"\n(d) Vergleich der Referenzjahre: Median der Nachtleistung [kW], {night_hours:g} h Nacht, "
        f"q{TABLE_QUANTILE}"
    )
    year_table = {
        f"{capacity_label(row)}, {variant_label(row)}": {
            year: NOT_FEASIBLE if np.isnan(row[f"power_kw_{year}"]) else f"{row[f'power_kw_{year}']:.1f}"
            for year in years
        }
        for _, row in reference.iterrows()
    }
    print(pd.DataFrame(year_table).T.to_string())


def main(argv=None) -> pd.DataFrame:
    args = parse_args(argv)
    start_time = time.time()
    results = run_scenarios(args)
    results.to_csv(RESULTS_PATH, index=False)
    print("Wrote", RESULTS_PATH)

    night_hours = args.night_hours[0]
    if TABLE_NIGHT_HOURS in args.night_hours:
        night_hours = TABLE_NIGHT_HOURS
    print_tables(results, night_hours, args.years)
    print(f"\nRuntime: {time.time() - start_time:.0f} s")
    return results


if __name__ == "__main__":
    main()
