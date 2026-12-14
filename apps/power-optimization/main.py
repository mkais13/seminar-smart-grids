"""Ermittelt die kleinste konstante Ladeleistung eines Busdepot-Speichers für die Bedarfsprofile.

Liest den Tagesbedarf jedes Referenzjahres aus
``dataset/daily_demand_<year>.csv`` (geschrieben von
``apps/energy-comsumption/scripts/prepare_optimization_data.py``) und führt
``general.optimize_charging_power`` (Bisektion) sowie zum Vergleich
``general.optimize_charging_power_iterative`` für jede Kombination aus Jahr × Kapazität ×
Segmenten (und Faktor) aus. Die Auslegungsleistung ist das Maximum über die Jahre.
Kombinationen mit Tagen, deren Segmentbedarf die Kapazität übersteigt, gelten als
unzulässig („nicht machbar“). ``--segments k`` teilt jeden Tag in k Segmente
(k − 1 Zwischenladungen, Standardanteile aus ``general.default_charging_shares``,
gleiche Bedarfsanteile); ``--factors`` behält den alten optimistischen
Kapazitätsfaktor zum Vergleich bei.

Depot-Zwischenladung (Hamburger Referenz, nur Bisektion): ``--depot`` ersetzt die Segment-
varianten durch Nachtladung (``--charging-hours`` h, Leistung gesucht) plus
``--intermediate-count`` Zwischenladungen mit fester Leistung ``--intermediate-power``
(Standard 150 kW) und Dauer ``--intermediate-hours`` je Ladung (zusätzlich zur Nachtladung).

Beispiel::

    uv run --no-active main.py --capacities 350 500 --segments 1 2 3 --years 1996 2022
    uv run --no-active main.py --depot --capacities 500 --intermediate-count 0 1 2
"""

import argparse
import pathlib
import re

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from general import (
    StorageParams,
    default_charging_shares,
    depot_intermediate_params,
    optimize_charging_power,
    optimize_charging_power_iterative,
)

# <repo-root>/dataset (main.py liegt in <repo-root>/apps/power-optimization)
DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"

CAPACITIES_KWH = [350.0, 500.0, 600.0, 780.0]
FACTORS = [1.0]
SEGMENTS = [1, 2, 3]
INTERMEDIATE_POWER_KW = 150.0  # feste Leistung der Depot-Zwischenladung (Hamburg)
INTERMEDIATE_HOURS = [0.5, 1.0, 2.0]
INTERMEDIATE_COUNTS = [0, 1, 2]
EXTRA_CAPACITY_KWH = 0.0  # Platzhalter, nicht validiert
CHARGING_HOURS = 8  # Platzhalter, nicht validiert
NOT_FEASIBLE = "nicht machbar"


def load_demand(years: list[int] | None = None) -> dict[int, pd.DataFrame]:
    """Lädt die ``daily_demand_<year>.csv``-Dateien (alle oder nur ``years``), geschlüsselt nach Jahr.

    Löst FileNotFoundError aus, wenn eine Datei (oder ein angefordertes Jahr) fehlt.
    """
    paths = {
        int(match.group(1)): path
        for path in DATASET_DIR.glob("daily_demand_*.csv")
        if (match := re.fullmatch(r"daily_demand_(\d{4})\.csv", path.name))
    }
    if years is not None:
        missing = [year for year in years if year not in paths]
        if missing:
            raise FileNotFoundError(
                f"No daily_demand_<year>.csv in {DATASET_DIR} for years {missing}. Run "
                "apps/energy-comsumption/scripts/prepare_optimization_data.py first."
            )
        paths = {year: paths[year] for year in years}
    if not paths:
        raise FileNotFoundError(
            f"No daily_demand_<year>.csv found in {DATASET_DIR}. Run "
            "apps/energy-comsumption/scripts/explore_weather_zurich.py and then "
            "apps/energy-comsumption/scripts/prepare_optimization_data.py first."
        )
    return {
        year: pd.read_csv(path, parse_dates=["date"]) for year, path in sorted(paths.items())
    }


def parse_args() -> argparse.Namespace:
    """Liest die Kommandozeilenoptionen ein."""
    parser = argparse.ArgumentParser(
        description="Smallest constant charging power without storage deficit."
    )
    parser.add_argument("--capacities", type=float, nargs="+", default=CAPACITIES_KWH)
    parser.add_argument(
        "--segments",
        type=int,
        nargs="+",
        default=SEGMENTS,
        help="Segmente k pro Tag (k - 1 Zwischenladungen), Standardanteile",
    )
    parser.add_argument(
        "--factors",
        type=float,
        nargs="+",
        default=FACTORS,
        help="optimistische Kapazitaetsfaktoren (>= 1), nur zum Vergleich",
    )
    parser.add_argument("--extra-capacity", type=float, default=EXTRA_CAPACITY_KWH)
    parser.add_argument(
        "--charging-hours",
        type=int,
        default=CHARGING_HOURS,
        help="charge at full power during the first N hours of the day (0..24)",
    )
    parser.add_argument(
        "--years",
        type=int,
        nargs="+",
        default=None,
        help="reference years to use (default: all daily_demand_<year>.csv files)",
    )
    parser.add_argument(
        "--depot",
        action="store_true",
        help="Depot-Zwischenladung: Nachtladung (--charging-hours) plus feste Zwischenladungen",
    )
    parser.add_argument(
        "--intermediate-power",
        type=float,
        default=INTERMEDIATE_POWER_KW,
        help="feste Leistung der Zwischenladung in kW (nur mit --depot)",
    )
    parser.add_argument(
        "--intermediate-hours",
        type=float,
        nargs="+",
        default=INTERMEDIATE_HOURS,
        help="Dauer je Zwischenladung in h, zusaetzlich zur Nachtladung (nur mit --depot)",
    )
    parser.add_argument(
        "--intermediate-count",
        type=int,
        nargs="+",
        default=INTERMEDIATE_COUNTS,
        help="Anzahl Zwischenladungen pro Tag (nur mit --depot)",
    )
    parser.add_argument("--plot-capacity", type=float, default=None)
    parser.add_argument("--plot-segments", type=int, default=None)
    parser.add_argument("--plot-factor", type=float, default=None)
    return parser.parse_args()


def _fmt_power(value: float) -> str:
    return NOT_FEASIBLE if np.isnan(value) else f"{value:.1f}"


def run_depot(args, demand_by_year: dict[int, pd.DataFrame]) -> None:
    """Depotmodus: Nachtleistung je Kapazität × Zwischenladungen × Dauer (nur Bisektion).

    Für 0 Zwischenladungen ist die Dauer ohne Bedeutung (eine Zeile). Die Auslegungs-
    leistung ist das Maximum über die Jahre; Kombinationen mit Defizit trotz maximaler
    Nachtladung gelten als „nicht machbar“.
    """
    years = list(demand_by_year)
    variants = []
    for n in args.intermediate_count:
        for t in [None] if n == 0 else args.intermediate_hours:
            if (n, t) not in variants:
                variants.append((n, t))
    rows = []
    for capacity in args.capacities:
        for n, t in variants:
            params = depot_intermediate_params(
                capacity,
                args.charging_hours,
                n,
                t if t is not None else 1.0,
                args.intermediate_power,
                args.extra_capacity,
            )
            results = {
                y: optimize_charging_power(demand_by_year[y]["demand_kwh"].to_numpy(), params)
                for y in years
            }
            powers = np.array([results[y].power_kw for y in years])
            feasible = all(results[y].feasible for y in years)
            row = {"capacity_kwh": capacity, "n_inter": n, "t_inter_h": "-" if t is None else t}
            for y in years:
                row[f"P_night_{y}"] = _fmt_power(results[y].power_kw)
            row["design_kw"] = _fmt_power(float(np.max(powers)) if feasible else float("nan"))
            row["infeasible_days_max"] = max(len(results[y].infeasible_days) for y in years)
            rows.append(row)
    print(
        f"Depot: Nachtladung {args.charging_hours} h, Zwischenladung {args.intermediate_power:g} kW "
        "(je Bus, ohne Depotspitze)"
    )
    print(pd.DataFrame(rows).to_string(index=False))


def main():
    """Führt alle Kombinationen aus, gibt die Übersichtstabelle aus und liefert die Abbildungen.

    ``--charging-hours N`` lädt in den Stunden 0..N-1 jedes Tages mit voller Leistung.
    Ohne ``--plot-capacity/--plot-segments/--plot-factor`` zeigt der Speicherplot je
    Kapazität die kleinste zulässige Variante (wenigste Segmente, dann kleinster
    Faktor) im Auslegungsjahr.
    """
    args = parse_args()
    if not 0 <= args.charging_hours <= 24:
        raise ValueError("--charging-hours must be within [0, 24]")
    profile = [1.0] * args.charging_hours + [0.0] * (24 - args.charging_hours)

    demand_by_year = load_demand(args.years)
    years = list(demand_by_year)
    if args.depot:
        run_depot(args, demand_by_year)
        return []
    variants = [(k, f) for k in args.segments for f in args.factors]  # (Segmente, Faktor)
    runs = {}  # (Kapazität, Segmente, Faktor) -> Parameter, Bisektion je Jahr, Auslegung
    rows = []
    for capacity in args.capacities:
        for segments, factor in variants:
            params = StorageParams(
                capacity_kwh=capacity,
                extra_capacity_kwh=args.extra_capacity,
                charging_profile=profile,
                intermediate_charging_factor=factor,
                charging_shares=default_charging_shares(segments),
            )
            bis = {}
            ite = {}
            for year, df in demand_by_year.items():
                demand = df["demand_kwh"].to_numpy()
                bis[year] = optimize_charging_power(demand, params)
                ite[year] = optimize_charging_power_iterative(demand, params)

            powers = np.array([bis[y].power_kw for y in years])
            iter_powers = np.array([ite[y].power_kw for y in years])
            n_infeasible = max(len(bis[y].infeasible_days) for y in years)
            feasible = n_infeasible == 0
            design = float(np.max(powers)) if feasible else float("nan")
            design_year = years[int(np.argmax(powers))] if feasible else None
            runs[(capacity, segments, factor)] = {
                "params": params,
                "bisection": bis,
                "design": design,
                "design_year": design_year,
            }
            row = {
                "capacity_kwh": capacity,
                "segments": segments,
                "factor": factor,
                "c_eff_kwh": params.total_capacity_kwh,
            }
            for y in years:
                row[f"P_{y}"] = _fmt_power(bis[y].power_kw)
            row["design_kw"] = _fmt_power(design)
            row["design_year"] = design_year if feasible else "-"
            row["iterative_design_kw"] = _fmt_power(
                float(np.max(iter_powers)) if feasible else float("nan")
            )
            row["infeasible_days_max"] = n_infeasible if n_infeasible else 0
            row["_design"] = design
            rows.append(row)
    table = pd.DataFrame(rows)
    print(table.drop(columns="_design").to_string(index=False))

    if (
        args.plot_capacity is not None
        or args.plot_segments is not None
        or args.plot_factor is not None
    ):
        capacities = [args.plot_capacity] if args.plot_capacity is not None else args.capacities
        segs = [args.plot_segments] if args.plot_segments is not None else args.segments
        factors = [args.plot_factor] if args.plot_factor is not None else args.factors
        combos = [
            (c, k, f) for c in capacities for k in segs for f in factors if (c, k, f) in runs
        ]
        if not combos:
            raise ValueError(
                "--plot-capacity/--plot-segments/--plot-factor not among the computed combinations"
            )
    else:
        combos = []
        for capacity in args.capacities:
            ok = [v for v in variants if not np.isnan(runs[(capacity, *v)]["design"])]
            if ok:
                combos.append((capacity, *min(ok)))

    figures = []
    if combos:
        fig, axes = plt.subplots(
            len(combos), 1, figsize=(10, 3.2 * len(combos)), sharex=True, squeeze=False
        )
        for ax, (capacity, segments, factor) in zip(axes[:, 0], combos):
            run = runs[(capacity, segments, factor)]
            year = run["design_year"]
            label = f"C={capacity:g} kWh, {segments} segment(s), factor {factor:g}"
            if year is None:
                ax.set_title(f"{label}: {NOT_FEASIBLE}")
                continue
            sim = run["bisection"][year].simulation
            df = demand_by_year[year]
            day = df["date"].dt.day_of_year
            ax.plot(day, df["demand_kwh"], color="grey", alpha=0.6, label="Demand")
            ax.plot(day, sim.start_storage_kwh, label="Storage start of day")
            ax.plot(day, sim.end_storage_kwh, label="Storage end of day")
            ax.axhline(run["params"].total_capacity_kwh, color="r", linestyle="--", label="C_eff")
            ax.set_ylabel("kWh")
            ax.set_title(f"{label}, year {year}: {run['design']:.1f} kW")
            ax.legend(loc="best", fontsize="small")
        axes[-1, 0].set_xlabel("Day of year")
        fig.tight_layout()
        figures.append(fig)

    grid = table.pivot(index="capacity_kwh", columns=["segments", "factor"], values="_design")
    grid = grid.reindex(index=args.capacities, columns=pd.MultiIndex.from_tuples(variants))
    fig_h, ax = plt.subplots(figsize=(1.6 * len(variants) + 3, 1.0 * len(args.capacities) + 2))
    image = ax.imshow(grid.to_numpy(dtype=float), cmap="viridis_r", aspect="auto")
    ax.set_xticks(
        range(len(variants)),
        [f"k={k}" + (f", x{f:g}" if f != 1 else "") for k, f in variants],
    )
    ax.set_yticks(range(len(args.capacities)), [f"{c:g}" for c in args.capacities])
    ax.set_xlabel("Segments k (and optimistic capacity factor)")
    ax.set_ylabel("Capacity [kWh]")
    for i, c in enumerate(args.capacities):
        for j, v in enumerate(variants):
            value = grid.loc[c, v]
            ax.text(j, i, "n/a" if np.isnan(value) else f"{value:.1f}", ha="center", va="center")
    fig_h.colorbar(image, ax=ax, label="Design power [kW]")
    ax.set_title("Design power (max over years, n/a = not feasible)")
    fig_h.tight_layout()
    figures.append(fig_h)
    return figures


if __name__ == "__main__":
    main()
    plt.show()
