import pathlib

import numpy as np
import pandas as pd
from general import (
    DepotParams,
    draw_random_years,
    evaluate_design,
    median_power,
    optimize_random_years,
)

DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"
RESULTS_PATH = DATASET_DIR / "results.csv"

REFERENCE_YEARS = [1996, 2010, 2022]
DESIGN_YEAR = 2010
CAPACITIES_KWH = [534.0, 588.0, 712.0, 777.0]
NIGHT_HOURS = 8
INTERMEDIATE_VARIANTS = [(0, 0.0), (1, 0.5), (1, 1.0), (1, 2.0)]
INTERMEDIATE_POWER_KW = 150.0
QUANTILES = [50, 90, 95]
TABLE_QUANTILE = 95
N_YEARS = 10_000
DESIGN_SEED = 1
EVALUATION_COLUMNS = ["share_years_with_deficit", "mean_deficit_days", "mean_unserved_kwh"]
NOT_FEASIBLE = "nicht machbar"


def load_demand() -> tuple[dict, dict]:
    candidates_by_year = {}
    eval_samples_by_year = {}
    for year in REFERENCE_YEARS:
        csv_path = DATASET_DIR / f"bus_day_demand_{year}.csv"
        samples_path = DATASET_DIR / f"daily_demand_eval_samples_{year}.npy"
        for path in (csv_path, samples_path):
            if not path.exists():
                raise FileNotFoundError(
                    f"{path} not found. Run apps/energy-comsumption/scripts/"
                    "prepare_optimization_data.py first."
                )
        candidates_df = pd.read_csv(csv_path)
        for quantile in QUANTILES:
            if f"energy_q{quantile}_kwh" not in candidates_df:
                raise ValueError(f"column energy_q{quantile}_kwh missing in {csv_path}")
        by_date = candidates_df.groupby("date", sort=True)
        candidates_by_year[year] = {
            quantile: [group.to_numpy() for _, group in by_date[f"energy_q{quantile}_kwh"]]
            for quantile in QUANTILES
        }
        eval_samples_by_year[year] = np.load(samples_path)
        assert by_date.ngroups == len(eval_samples_by_year[year]), "CSV/samples mismatch"
    return candidates_by_year, eval_samples_by_year


def run_combination(params: DepotParams, demand_by_year: dict, eval_samples) -> dict:
    row = {}
    for year, demand_kwh in demand_by_year.items():
        powers_kw = optimize_random_years(demand_kwh, params)
        row[f"power_kw_{year}"] = median_power(powers_kw)
        if year == DESIGN_YEAR:
            row["share_feasible_years"] = float(np.isfinite(powers_kw).mean())
    design_power_kw = row[f"power_kw_{DESIGN_YEAR}"]
    row = {key: np.nan if np.isinf(value) else value for key, value in row.items()}
    row["feasible"] = bool(np.isfinite(design_power_kw))
    row["design_power_kw"] = row[f"power_kw_{DESIGN_YEAR}"]
    row["design_year"] = DESIGN_YEAR
    if row["feasible"]:
        evaluation = evaluate_design(design_power_kw, params, eval_samples, N_YEARS)
        for column in EVALUATION_COLUMNS:
            row[column] = evaluation[column]
    return row


def run_scenarios() -> pd.DataFrame:
    candidates_by_year, eval_samples_by_year = load_demand()
    rows = []
    for quantile in QUANTILES:
        demand_by_year = {
            year: draw_random_years(candidates_by_year[year][quantile], N_YEARS, DESIGN_SEED)
            for year in REFERENCE_YEARS
        }
        for capacity in CAPACITIES_KWH:
            for count, hours in INTERMEDIATE_VARIANTS:
                params = DepotParams(capacity, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
                rows.append(
                    {
                        "capacity_kwh": capacity,
                        "night_hours": NIGHT_HOURS,
                        "intermediate_count": count,
                        "intermediate_hours": hours,
                        "quantile": quantile,
                        **run_combination(
                            params, demand_by_year, eval_samples_by_year[DESIGN_YEAR]
                        ),
                    }
                )
        print(f"Quantil {quantile} % fertig")
    sort_columns = ["capacity_kwh", "intermediate_count", "intermediate_hours", "quantile"]
    return pd.DataFrame(rows).sort_values(sort_columns, ignore_index=True)


def variant_label(row: pd.Series) -> str:
    if row["intermediate_count"] == 0:
        return "n=0"
    return f"n={row['intermediate_count']}, t={row['intermediate_hours']:g}h"


def capacity_label(row: pd.Series) -> str:
    return f"C={row['capacity_kwh']:g}"


def print_table(title: str, selection: pd.DataFrame, row_label, column_label, cell) -> None:
    print(f"\n{title}")
    table = {}
    for _, row in selection.iterrows():
        text = cell(row) if row["feasible"] else NOT_FEASIBLE
        table.setdefault(row_label(row), {})[column_label(row)] = text
    print(pd.DataFrame(table).T.to_string())


def print_tables(results: pd.DataFrame) -> None:
    reference = results[results["quantile"] == TABLE_QUANTILE]
    print_table(
        f"(a) Auslegungsleistung [kW] / Anteil machbarer Jahre, Auslegungsjahr {DESIGN_YEAR}, "
        f"{NIGHT_HOURS} h Nacht, q{TABLE_QUANTILE}",
        reference,
        capacity_label,
        variant_label,
        lambda row: f"{row['design_power_kw']:.1f} / {100 * row['share_feasible_years']:.1f} %",
    )
    print_table(
        f"(b) Quantil je Fahrt, {NIGHT_HOURS} h Nacht: Auslegungsleistung [kW] / "
        "Anteil Jahre mit Defizit",
        results,
        lambda row: f"{capacity_label(row)}, {variant_label(row)}",
        lambda row: f"q{int(row['quantile'])}",
        lambda row: f"{row['design_power_kw']:.1f} / {100 * row['share_years_with_deficit']:.1f} %",
    )
    print_table(
        f"(c) Defizitkennzahlen, {NIGHT_HOURS} h Nacht, q{TABLE_QUANTILE}: Defizittage je Jahr / "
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
        f"\n(d) Vergleich der Referenzjahre: Median der Nachtleistung [kW], {NIGHT_HOURS} h Nacht, "
        f"q{TABLE_QUANTILE}"
    )
    year_table = {
        f"{capacity_label(row)}, {variant_label(row)}": {
            year: NOT_FEASIBLE if np.isnan(row[f"power_kw_{year}"]) else f"{row[f'power_kw_{year}']:.1f}"
            for year in REFERENCE_YEARS
        }
        for _, row in reference.iterrows()
    }
    print(pd.DataFrame(year_table).T.to_string())


def main() -> None:
    results = run_scenarios()
    results.to_csv(RESULTS_PATH, index=False)
    print("Wrote", RESULTS_PATH)
    print_tables(results)


if __name__ == "__main__":
    main()
