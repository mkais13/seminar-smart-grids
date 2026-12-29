"""Auslegung der Nachtladeleistung eines Busdepot-Speichers (Szenarioanalyse).

Liest die Tagesbedarfsprofile der Referenzjahre aus ``dataset/daily_demand_<year>.csv``
und die Evaluationssamples ``dataset/daily_demand_eval_samples_<year>.npy`` (beide
geschrieben von ``apps/energy-comsumption/scripts/prepare_optimization_data.py``).

Für jede Kombination aus Kapazität × Nachtstunden × Zwischenladung (Anzahl, Dauer) ×
Bedarfsquantil gilt:

1. Je Referenzjahr wird mit ``optimize_night_power`` (Bisektion) die kleinste
   Nachtleistung bestimmt, die den Bedarf des Quantils (Spalte ``energy_q<Q>_kwh``) deckt.
   Die Auslegungsleistung ist die des Auslegungsjahres 2010 (meiste Eistage 1991-2025);
   ist es unzulässig (Segmentbedarf größer als die Kapazität, oder Defizit trotz voller
   Nachtladung), ist die Kombination "nicht machbar". 1996 (kältestes) und 2022 (wärmstes
   Jahr) dienen nur dem Vergleich, der die Wahl von 2010 begründet (Tabelle d).
2. Die Auslegungsleistung wird mit ``evaluate_design`` gegen die unabhängigen
   Evaluationssamples des Auslegungsjahres geprüft: An wie vielen Tagen pro Jahr entsteht
   ein Defizit, wenn der reale Bedarf zufällig ist?

q100 ist das empirische Maximum der Designsamples (das 100-%-Quantil der
Lognormalverteilung ist unendlich) und hängt daher von der Anzahl der Samples ab.

Die Zwischenladung (Hamburger Referenz) hat feste Leistung (Standard 150 kW) und kommt
zusätzlich zur Nachtladung hinzu, je Bus und ohne Depotspitze.

Ergebnis: ``dataset/results.csv`` (eine Zeile je Kombination) und vier Tabellen auf der
Konsole.

Beispiel::

    uv run --no-active --all-packages python main.py
    uv run --no-active --all-packages python main.py --capacities 777 --night-hours 8
"""

import argparse
import pathlib
import time

import numpy as np
import pandas as pd
from general import DepotParams, evaluate_design, optimize_night_power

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
NIGHT_HOURS = [4, 8, 12, 16]
INTERMEDIATE_COUNTS = [0, 1, 2]
INTERMEDIATE_HOURS = [0.5, 1.0, 2.0]
INTERMEDIATE_POWER_KW = 150.0
QUANTILES = [50, 90, 95, 100]  # Prozent; 100 = empirisches Maximum der Designsamples
N_SYNTHETIC_YEARS = 1000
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
        "--quantiles", type=int, nargs="+", default=QUANTILES, help="in percent, 100 = maximum"
    )
    parser.add_argument("--years", type=int, nargs="+", default=REFERENCE_YEARS)
    parser.add_argument(
        "--design-year", type=int, default=DESIGN_YEAR, help="must be one of --years"
    )
    parser.add_argument("--n-years", type=int, default=N_SYNTHETIC_YEARS)
    args = parser.parse_args(argv)
    if args.design_year not in args.years:
        parser.error(f"--design-year {args.design_year} is not in --years")
    return args


def load_demand(years: list[int], quantiles: list[int]) -> tuple[dict, dict]:
    """Lädt je Jahr die Quantilprofile (DataFrame) und die Evaluationssamples (Array)."""
    demand_by_year = {}
    eval_samples_by_year = {}
    for year in years:
        csv_path = DATASET_DIR / f"daily_demand_{year}.csv"
        samples_path = DATASET_DIR / f"daily_demand_eval_samples_{year}.npy"
        for path in (csv_path, samples_path):
            if not path.exists():
                raise FileNotFoundError(
                    f"{path} not found. Run apps/energy-comsumption/scripts/"
                    "prepare_optimization_data.py first."
                )
        demand_by_year[year] = pd.read_csv(csv_path)
        eval_samples_by_year[year] = np.load(samples_path)
        assert len(demand_by_year[year]) == len(eval_samples_by_year[year]), "CSV/samples mismatch"
        for quantile in quantiles:
            if f"energy_q{quantile}_kwh" not in demand_by_year[year]:
                raise ValueError(f"column energy_q{quantile}_kwh missing in {csv_path}")
    return demand_by_year, eval_samples_by_year


def intermediate_variants(args) -> list[tuple[int, float]]:
    """Varianten (Anzahl, Dauer in h) der Zwischenladung; bei Anzahl 0 ist die Dauer 0."""
    variants = []
    for count in args.intermediate_count:
        for hours in [0.0] if count == 0 else args.intermediate_hours:
            if (count, hours) not in variants:
                variants.append((count, hours))
    return variants


def run_combination(
    params: DepotParams, quantile: int, demand_by_year, eval_samples_by_year, design_year, n_years
) -> dict:
    """Eine Ergebniszeile: Leistung je Jahr; Auslegung und Auswertung für ``design_year``."""
    years = list(demand_by_year)
    results = {}
    for year in years:
        demand_kwh = demand_by_year[year][f"energy_q{quantile}_kwh"].to_numpy()
        results[year] = optimize_night_power(demand_kwh, params)
    design = results[design_year]

    row = {f"power_kw_{year}": results[year].power_kw for year in years}
    row["feasible"] = design.feasible
    row["n_infeasible_days"] = len(design.infeasible_days)
    row["design_power_kw"] = design.power_kw
    row["design_year"] = design_year
    if design.feasible:
        evaluation = evaluate_design(
            design.power_kw, params, eval_samples_by_year[design_year], n_years
        )
        for column in EVALUATION_COLUMNS:
            row[column] = evaluation[column]
    return row


def run_scenarios(args) -> pd.DataFrame:
    """Führt alle Kombinationen aus; eine Ergebniszeile je Kombination."""
    demand_by_year, eval_samples_by_year = load_demand(args.years, args.quantiles)
    rows = []
    start_time = time.time()
    for capacity in args.capacities:
        for night_hours in args.night_hours:
            for count, hours in intermediate_variants(args):
                params = DepotParams(capacity, night_hours, count, hours, args.intermediate_power)
                for quantile in args.quantiles:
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
                            quantile,
                            demand_by_year,
                            eval_samples_by_year,
                            args.design_year,
                            args.n_years,
                        )
                    )
                    rows.append(row)
            elapsed_seconds = time.time() - start_time
            print(f"C={capacity:g} kWh, {night_hours:g} h Nacht fertig ({elapsed_seconds:.0f} s)")
    return pd.DataFrame(rows)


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
        f"(a) Auslegungsleistung [kW], Auslegungsjahr {int(results['design_year'].iloc[0])}, "
        f"{night_hours:g} h Nacht, q{TABLE_QUANTILE}",
        reference,
        capacity_label,
        variant_label,
        lambda row: f"{row['design_power_kw']:.1f}",
    )
    print_table(
        f"(b) Wert der Sicherheitszuschläge, {night_hours:g} h Nacht: Auslegungsleistung [kW] / "
        "mittlere Defizittage je Jahr",
        night,
        lambda row: f"{capacity_label(row)}, {variant_label(row)}",
        lambda row: f"q{int(row['quantile'])}",
        lambda row: f"{row['design_power_kw']:.1f} / {row['mean_deficit_days']:.2f}",
    )
    print_table(
        f"(c) Defizitkennzahlen, {night_hours:g} h Nacht, q{TABLE_QUANTILE}: Defizittage je Jahr / "
        "Anteil Jahre mit Defizit / ungedeckte kWh je Jahr",
        reference,
        capacity_label,
        variant_label,
        lambda row: (
            f"{row['mean_deficit_days']:.2f} / {row['share_years_with_deficit']:.2f} / "
            f"{row['mean_unserved_kwh']:.1f}"
        ),
    )
    print(
        f"\n(d) Vergleich der Referenzjahre: kleinste Nachtleistung [kW], {night_hours:g} h Nacht, "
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
