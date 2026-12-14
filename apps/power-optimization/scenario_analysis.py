"""Szenarioanalyse: Lohnen sich Sicherheitszuschläge (höhere Bedarfsquantile)?

Für jedes Referenzjahr × Kapazität × Segmente pro Tag × (optimistischer Kapazitäts-
faktor) × Ladestunden × Bedarfsquantil wird die kleinste konstante Ladeleistung
bestimmt (Bisektion; der Tagesbedarf ist das gewählte Quantil des Designsets, siehe
``prepare_optimization_data.py``). Zulässige Auslegungen werden anschließend gegen die
unabhängigen Evaluationssamples (``dataset/daily_demand_eval_samples_<year>.npy``)
mit ``general.evaluate_design`` ausgewertet: An wie vielen Tagen pro Jahr entsteht ein
Defizit, wenn der reale Bedarf zufällig ist? Die Auslegungsleistung einer Kombination
ist das Maximum über die Referenzjahre; sie wird auf jedem Jahr ausgewertet, und das
schlechteste Jahr wird berichtet.

q100 ist das empirische Maximum der Designsamples (das 100-%-Quantil der Gamma-Verteilung
ist unendlich) und hängt daher von der Anzahl der Samples ab.

Ergebnisse: ``dataset/scenario_results.csv`` (eine Zeile je Jahr × Kombination).

Beispiel::

    uv run --no-active scenario_analysis.py --capacities 780 --segments 1 2 --hours 8 12
    uv run --no-active scenario_analysis.py --depot

``--depot`` startet stattdessen die Depot-Zwischenladung (Hamburger Referenz, siehe
``general.depot_intermediate_params``): Kapazität × Nachtstunden (``--hours``) × Zahl der
Zwischenladungen × Dauer × Quantil; die Nachtleistung wird minimiert, die Zwischenladung
hat feste Leistung (``--intermediate-power``, 150 kW) und kommt zur Nachtladung hinzu.
Ergebnisse: ``dataset/scenario_results_depot.csv``; die bestehende Analyse läuft dann nicht.

``--segments k`` teilt jeden Tag in k Segmente (k − 1 Zwischenladungen) mit den
Standardanteilen aus ``general.default_charging_shares`` und gleichen Bedarfsanteilen;
das ist das bevorzugte Modell. ``--factors`` (Standard 1) ist der alte optimistische
Kapazitätsfaktor; Tabelle (d) vergleicht beide bei 8 h und q95.
"""

import argparse
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from general import (
    StorageParams,
    default_charging_shares,
    depot_intermediate_params,
    evaluate_design,
    optimize_charging_power,
)
from main import DATASET_DIR, NOT_FEASIBLE, load_demand

CAPACITIES_KWH = [350.0, 500.0, 600.0, 780.0]
SEGMENTS = [1, 2, 3]
FACTORS = [1.0]
# Varianten (Segmente, Faktor) des Vergleichs in Tabelle (d)
COMPARISON_VARIANTS = [(1, 1.0), (1, 2.0), (1, 3.0), (2, 1.0), (3, 1.0)]
CHARGING_HOURS = [4, 8, 12, 16]
QUANTILES = [50, 90, 95, 100]  # Prozent; 100 = empirisches Maximum der Designsamples
N_YEARS = 1000
EVAL_COLUMNS = [
    "share_years_with_deficit",
    "mean_deficit_days",
    "p95_deficit_days",
    "mean_unserved_kwh",
    "max_deficit_kwh",
]
RESULTS_PATH = DATASET_DIR / "scenario_results.csv"
DEPOT_RESULTS_PATH = DATASET_DIR / "scenario_results_depot.csv"
INTERMEDIATE_POWER_KW = 150.0
INTERMEDIATE_HOURS = [0.5, 1.0, 2.0]
INTERMEDIATE_COUNTS = [0, 1, 2]


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Value of safety margins in the charging power.")
    parser.add_argument("--capacities", type=float, nargs="+", default=CAPACITIES_KWH)
    parser.add_argument("--segments", type=int, nargs="+", default=SEGMENTS)
    parser.add_argument(
        "--factors",
        type=float,
        nargs="+",
        default=FACTORS,
        help="optimistische Kapazitaetsfaktoren (Vergleich mit dem Segmentmodell)",
    )
    parser.add_argument("--hours", type=int, nargs="+", default=CHARGING_HOURS)
    parser.add_argument(
        "--quantiles", type=int, nargs="+", default=QUANTILES, help="in percent, 100 = maximum"
    )
    parser.add_argument("--years", type=int, nargs="+", default=None)
    parser.add_argument("--n-years", type=int, default=N_YEARS, help="synthetic years per evaluation")
    parser.add_argument(
        "--depot",
        action="store_true",
        help="Depot-Zwischenladung statt der bisherigen Analyse (Quantile: --quantiles)",
    )
    parser.add_argument("--intermediate-power", type=float, default=INTERMEDIATE_POWER_KW)
    parser.add_argument("--intermediate-hours", type=float, nargs="+", default=INTERMEDIATE_HOURS)
    parser.add_argument("--intermediate-count", type=int, nargs="+", default=INTERMEDIATE_COUNTS)
    return parser.parse_args(argv)


def load_eval_samples(years: list[int]) -> dict[int, np.ndarray]:
    samples = {}
    for year in years:
        path = DATASET_DIR / f"daily_demand_eval_samples_{year}.npy"
        if not path.exists():
            raise FileNotFoundError(
                f"{path} not found. Run apps/energy-comsumption/scripts/prepare_optimization_data.py."
            )
        samples[year] = np.load(path)
    return samples


def run_scenarios(args) -> pd.DataFrame:
    """Führt alle Kombinationen aus; eine Ergebniszeile je Jahr × Kombination."""
    demand_by_year = load_demand(args.years)
    years = list(demand_by_year)
    eval_samples = load_eval_samples(years)
    for year in years:
        assert len(demand_by_year[year]) == len(eval_samples[year]), "CSV/eval sample mismatch"
        for q in args.quantiles:
            if f"energy_q{q}_kwh" not in demand_by_year[year]:
                raise ValueError(f"column energy_q{q}_kwh missing (re-run prepare_optimization_data.py)")

    rows = []
    start = time.time()
    for capacity in args.capacities:
        for segments in args.segments:
            for factor in args.factors:
                for hours in args.hours:
                    params = make_params(capacity, segments, factor, hours)
                    for q in args.quantiles:
                        rows.extend(
                            combination_rows(
                                params, capacity, segments, factor, hours, q,
                                demand_by_year, eval_samples, args.n_years,
                            )
                        )
                print(
                    f"C={capacity:g} kWh, {segments} Segment(e), Faktor {factor:g} fertig "
                    f"({time.time() - start:.0f} s)",
                    flush=True,
                )
    return pd.DataFrame(rows)


def make_params(capacity: float, segments: int, factor: float, hours: int) -> StorageParams:
    """Speicherparameter mit Standard-Ladeanteilen für ``segments`` Segmente."""
    return StorageParams(
        capacity_kwh=capacity,
        charging_profile=[1.0] * hours + [0.0] * (24 - hours),
        intermediate_charging_factor=factor,
        charging_shares=default_charging_shares(segments),
    )


def combination_rows(
    params, capacity, segments, factor, hours, q, demand_by_year, eval_samples, n_years
) -> list[dict]:
    """Ergebniszeilen (eine je Jahr) einer Kombination: Bisektion und Auswertung."""
    years = list(demand_by_year)
    results = {
        y: optimize_charging_power(demand_by_year[y][f"energy_q{q}_kwh"].to_numpy(), params)
        for y in years
    }
    powers = np.array([results[y].power_kw for y in years])
    feasible = all(results[y].feasible for y in years)
    design = float(np.max(powers)) if feasible else float("nan")
    design_year = years[int(np.argmax(powers))] if feasible else None
    rows = []
    for y in years:
        res = results[y]
        row = {
            "year": y,
            "capacity_kwh": capacity,
            "segments": segments,
            "factor": factor,
            "hours": hours,
            "quantile": q,
            "power_kw": res.power_kw,
            "feasible": res.feasible,
            "n_infeasible_days": len(res.infeasible_days),
            "design_power_kw": design,
            "design_year": design_year,
        }
        if res.feasible:
            own = evaluate_design(res.power_kw, params, eval_samples[y], n_years)
            row.update({f"own_{k}": v for k, v in own.items() if k in EVAL_COLUMNS})
        if feasible:
            ev = evaluate_design(design, params, eval_samples[y], n_years)
            row.update({f"design_{k}": v for k, v in ev.items() if k in EVAL_COLUMNS})
        rows.append(row)
    return rows


def summarize(results: pd.DataFrame) -> pd.DataFrame:
    """Eine Zeile je Kombination: Auslegungsleistung und Auswertung im schlechtesten Jahr."""
    key = ["capacity_kwh", "segments", "factor", "hours", "quantile"]
    agg = {"design_power_kw": "first", "design_year": "first"}
    agg.update({f"design_{k}": "max" for k in EVAL_COLUMNS})
    agg["n_infeasible_days"] = "max"
    return results.groupby(key, sort=False).agg(agg).reset_index()


def _fmt(power: float, year) -> str:
    return NOT_FEASIBLE if np.isnan(power) else f"{power:.1f} ({int(year)})"


def print_design_table(summary: pd.DataFrame, quantiles: list[int]) -> None:
    print("\n(a) Design power [kW] (max over years, driving year in brackets)")
    rows = []
    keys = ["capacity_kwh", "segments", "factor", "hours"]
    for (c, k, f, h), grp in summary.groupby(keys, sort=False):
        row = {"capacity": c, "segments": k, "factor": f, "hours": h}
        for q in sorted(quantiles, reverse=True):
            sel = grp[grp["quantile"] == q].iloc[0]
            row[f"q{q}"] = _fmt(sel["design_power_kw"], sel["design_year"])
        rows.append(row)
    print(pd.DataFrame(rows).to_string(index=False))


def print_year_table(
    results: pd.DataFrame, capacity: float, segments: int, factor: float, hours: int
) -> None:
    print(
        f"\n(b) Power per year [kW], C={capacity:g} kWh, {segments} Segment(e), "
        f"Faktor {factor:g}, {hours} h"
    )
    sel = results[
        (results["capacity_kwh"] == capacity)
        & (results["segments"] == segments)
        & (results["factor"] == factor)
        & (results["hours"] == hours)
    ]
    table = sel.pivot(index="year", columns="quantile", values="power_kw")
    table = table[sorted(table.columns, reverse=True)].add_prefix("q")
    print(table.round(1).astype(object).where(table.notna(), NOT_FEASIBLE).to_string())


def value_of_safety(summary: pd.DataFrame, baseline: int = 50) -> pd.DataFrame:
    """Vergleicht jedes Quantil mit dem Basisquantil je Kapazität × Segmente × Faktor × Stunden."""
    rows = []
    keys = ["capacity_kwh", "segments", "factor", "hours"]
    for (c, k, f, h), grp in summary.groupby(keys, sort=False):
        base = grp[grp["quantile"] == baseline]
        if base.empty or np.isnan(base.iloc[0]["design_power_kw"]):
            continue
        base = base.iloc[0]
        for _, r in grp.iterrows():
            if r["quantile"] == baseline or np.isnan(r["design_power_kw"]):
                continue
            d_kw = r["design_power_kw"] - base["design_power_kw"]
            avoided = base["design_mean_deficit_days"] - r["design_mean_deficit_days"]
            rows.append(
                {
                    "capacity": c,
                    "segments": k,
                    "factor": f,
                    "hours": h,
                    "quantile": int(r["quantile"]),
                    "d_kw": d_kw,
                    "d_pct": 100 * d_kw / base["design_power_kw"],
                    "deficit_days": r["design_mean_deficit_days"],
                    "deficit_days_base": base["design_mean_deficit_days"],
                    "share_years": r["design_share_years_with_deficit"],
                    "share_years_base": base["design_share_years_with_deficit"],
                    "unserved_kwh": r["design_mean_unserved_kwh"],
                    "unserved_kwh_base": base["design_mean_unserved_kwh"],
                    "kw_per_avoided_day": d_kw / avoided if avoided > 1e-9 else np.nan,
                }
            )
    return pd.DataFrame(rows)


def print_value_table(value: pd.DataFrame, n_years: int, baseline: int = 50) -> None:
    print(
        f"\n(c) Value of safety margins vs q{baseline}: design power evaluated on {n_years} "
        f"synthetic years per reference year (worst year); *_base = q{baseline} baseline"
    )
    if value.empty:
        print(f"no feasible baseline q{baseline} available")
        return
    print(value.round(2).to_string(index=False))


def print_comparison_table(args, hours: int = 8, q: int = 95) -> None:
    """Tabelle (d): optimistischer Kapazitätsfaktor ×2/×3 gegen Segmentmodell 2/3.

    Rechnet die Varianten ``COMPARISON_VARIANTS`` unabhängig von ``--segments`` und
    ``--factors`` für die gegebenen Stunden und das Quantil ``q`` (Auslegungsleistung
    als Maximum über die Jahre, Defizittage im schlechtesten Jahr).
    """
    demand_by_year = load_demand(args.years)
    eval_samples = load_eval_samples(list(demand_by_year))
    print(
        f"\n(d) Vergleich Kapazitaetsfaktor (optimistisch) vs. Segmentmodell, {hours} h, q{q}: "
        "Auslegungsleistung [kW] und Defizittage/Jahr (mittel, schlechtestes Jahr)"
    )
    rows = []
    for capacity in args.capacities:
        for segments, factor in COMPARISON_VARIANTS:
            params = make_params(capacity, segments, factor, hours)
            res = combination_rows(
                params, capacity, segments, factor, hours, q,
                demand_by_year, eval_samples, args.n_years,
            )
            first = res[0]
            ok = first["feasible"] and not np.isnan(first["design_power_kw"])
            name = f"Faktor x{factor:g}" if factor != 1 else f"{segments} Segment(e)"
            rows.append(
                {
                    "capacity": capacity,
                    "variant": name,
                    "design_kw": _fmt(first["design_power_kw"], first["design_year"]),
                    "deficit_days": (
                        max(r["design_mean_deficit_days"] for r in res) if ok else np.nan
                    ),
                }
            )
    print(pd.DataFrame(rows).round(2).to_string(index=False))


def depot_variants(args) -> list[tuple[int, float]]:
    """Varianten (n_inter, t_inter); bei n = 0 ist die Dauer bedeutungslos (t = 0)."""
    variants = []
    for n in args.intermediate_count:
        for t in [0.0] if n == 0 else args.intermediate_hours:
            if (n, t) not in variants:
                variants.append((n, t))
    return variants


def run_depot_scenarios(args) -> pd.DataFrame:
    """Depot-Szenarien: eine Ergebniszeile je Jahr × Kapazität × Nachtstunden × Variante × Quantil."""
    demand_by_year = load_demand(args.years)
    years = list(demand_by_year)
    eval_samples = load_eval_samples(years)
    for year in years:
        assert len(demand_by_year[year]) == len(eval_samples[year]), "CSV/eval sample mismatch"
        for q in args.quantiles:
            if f"energy_q{q}_kwh" not in demand_by_year[year]:
                raise ValueError(f"column energy_q{q}_kwh missing (re-run prepare_optimization_data.py)")
    rows = []
    start = time.time()
    for capacity in args.capacities:
        for hours in args.hours:
            for n, t in depot_variants(args):
                params = depot_intermediate_params(
                    capacity, hours, n, t if n else 1.0, args.intermediate_power
                )
                for q in args.quantiles:
                    for row in combination_rows(
                        params, capacity, 1 + n, 1.0, hours, q,
                        demand_by_year, eval_samples, args.n_years,
                    ):
                        row.pop("segments"), row.pop("factor")
                        row.update(n_inter=n, t_inter_h=t, intermediate_power_kw=args.intermediate_power)
                        rows.append(row)
            print(f"C={capacity:g} kWh, {hours} h Nacht fertig ({time.time() - start:.0f} s)", flush=True)
    return pd.DataFrame(rows)


def summarize_depot(results: pd.DataFrame) -> pd.DataFrame:
    """Eine Zeile je Kombination: Auslegungsleistung und Auswertung im schlechtesten Jahr."""
    key = ["capacity_kwh", "hours", "n_inter", "t_inter_h", "quantile"]
    agg = {"design_power_kw": "first", "design_year": "first", "n_infeasible_days": "max"}
    agg.update({f"design_{k}": "max" for k in EVAL_COLUMNS})
    return results.groupby(key, sort=False).agg(agg).reset_index()


def print_depot_tables(summary: pd.DataFrame, args, hours: int = 8, q: int = 95) -> None:
    """Kompakte Tabellen: Nachtleistung und Defizite je Kapazität × Zwischenladungsvariante."""
    if hours not in args.hours:
        hours = args.hours[0]
    if q not in args.quantiles:
        q = args.quantiles[0]
    sel = summary[(summary["hours"] == hours) & (summary["quantile"] == q)]
    variants = depot_variants(args)

    def label(n, t):
        return "n=0" if n == 0 else f"n={n}, t={t:g}h"

    def table(fmt):
        data = {}
        for capacity in args.capacities:
            row = {}
            for n, t in variants:
                r = sel[
                    (sel["capacity_kwh"] == capacity)
                    & (sel["n_inter"] == n)
                    & (sel["t_inter_h"] == t)
                ].iloc[0]
                row[label(n, t)] = fmt(r)
            data[capacity] = row
        out = pd.DataFrame(data).T
        out.index.name = "capacity_kwh"
        print(out.to_string())

    print(
        f"\n(e) Depot: Nachtleistung P_night [kW] (max über Jahre, Jahr in Klammern), {hours} h Nacht, "
        f"q{q}, Zwischenladung {args.intermediate_power:g} kW"
    )
    table(lambda r: _fmt(r["design_power_kw"], r["design_year"]))
    print(f"\n(f) Depot: mittlere Defizittage/Jahr bei Auslegungsleistung (schlechtestes Jahr), {hours} h, q{q}")
    table(
        lambda r: NOT_FEASIBLE if np.isnan(r["design_power_kw"]) else f"{r['design_mean_deficit_days']:.2f}",
    )
    print(f"\n(g) Depot: Anteil Jahre mit Defizit / mittlere ungedeckte kWh pro Jahr, {hours} h, q{q}")
    table(
        lambda r: NOT_FEASIBLE
        if np.isnan(r["design_power_kw"])
        else f"{r['design_share_years_with_deficit']:.2f} / {r['design_mean_unserved_kwh']:.1f}",
    )


def main_depot(args):
    start = time.time()
    results = run_depot_scenarios(args)
    results.to_csv(DEPOT_RESULTS_PATH, index=False)
    print("Wrote", DEPOT_RESULTS_PATH)
    summary = summarize_depot(results)
    print_depot_tables(summary, args)
    print(f"\nRuntime: {time.time() - start:.0f} s")
    return []


def make_plots(summary: pd.DataFrame, args) -> list:
    figures = []
    quantiles = sorted(args.quantiles)
    rep_hours = 8 if 8 in args.hours else args.hours[0]  # repräsentative Ladestunden

    # (1) Auslegungsleistung gegen Quantil, eine Linie je Ladestunden, Teilgrafik je Kapazität
    fig, axes = plt.subplots(
        1, len(args.capacities), figsize=(3.6 * len(args.capacities) + 1, 4), sharey=True, squeeze=False
    )
    for ax, capacity in zip(axes[0], args.capacities):
        sub = summary[summary["capacity_kwh"] == capacity]
        n_ok = sub.groupby(["segments", "factor"])["design_power_kw"].apply(lambda s: s.notna().sum())
        segments, factor = n_ok.idxmax()  # Variante mit den meisten zulässigen Punkten
        for hours in args.hours:
            line = sub[
                (sub["segments"] == segments) & (sub["factor"] == factor) & (sub["hours"] == hours)
            ].set_index("quantile")
            ax.plot(quantiles, line.reindex(quantiles)["design_power_kw"], marker="o", label=f"{hours} h")
        ax.set_xticks(quantiles, [f"q{q}" for q in quantiles])
        ax.set_title(f"C={capacity:g} kWh, {segments} Segment(e), Faktor {factor:g}")
        ax.set_xlabel("Demand quantile")
    axes[0, 0].set_ylabel("Design power [kW]")
    axes[0, -1].legend(title="Charging hours")
    fig.tight_layout()
    figures.append(fig)

    # (2) Zielkonflikt: Auslegungsleistung gegen mittlere Defizittage je Jahr
    fig, ax = plt.subplots(figsize=(8, 5))
    feas = summary.dropna(subset=["design_power_kw"])
    for _, grp in feas.groupby(["capacity_kwh", "segments", "factor", "hours"]):
        grp = grp.sort_values("quantile")
        ax.plot(grp["design_power_kw"], grp["design_mean_deficit_days"], color="grey", alpha=0.2, lw=0.6)
    for q in quantiles:
        grp = feas[feas["quantile"] == q]
        ax.scatter(grp["design_power_kw"], grp["design_mean_deficit_days"], s=14, label=f"q{q}")
    ax.set_yscale("symlog", linthresh=0.01)
    ax.set(
        xlabel="Design power [kW]",
        ylabel="Mean deficit days per year",
        title="Trade-off power vs. deficit days (grey: same scenario)",
    )
    ax.legend()
    fig.tight_layout()
    figures.append(fig)

    # (3) Heatmap Kapazität × Variante: Leistungsanstieg q95 gegenüber q50
    variants = [(k, f) for k in args.segments for f in args.factors]
    fig, ax = plt.subplots(figsize=(1.6 * len(variants) + 3, 1.0 * len(args.capacities) + 2))
    if 95 in args.quantiles and 50 in args.quantiles:
        grid = np.full((len(args.capacities), len(variants)), np.nan)
        for i, c in enumerate(args.capacities):
            for j, (k, f) in enumerate(variants):
                sub = summary[
                    (summary["capacity_kwh"] == c)
                    & (summary["segments"] == k)
                    & (summary["factor"] == f)
                    & (summary["hours"] == rep_hours)
                ].set_index("quantile")
                grid[i, j] = sub.loc[95, "design_power_kw"] - sub.loc[50, "design_power_kw"]
        image = ax.imshow(grid, cmap="viridis_r", aspect="auto")
        ax.set_xticks(
            range(len(variants)), [f"k={k}" + (f", x{f:g}" if f != 1 else "") for k, f in variants]
        )
        ax.set_yticks(range(len(args.capacities)), [f"{c:g}" for c in args.capacities])
        for i in range(grid.shape[0]):
            for j in range(grid.shape[1]):
                text = "n/a" if np.isnan(grid[i, j]) else f"{grid[i, j]:.1f}"
                ax.text(j, i, text, ha="center", va="center")
        fig.colorbar(image, ax=ax, label="Power increase [kW]")
    ax.set(
        xlabel="Segmente k (und optimistischer Kapazitaetsfaktor)",
        ylabel="Capacity [kWh]",
        title=f"Design power q95 - q50 ({rep_hours} h, n/a = not feasible)",
    )
    fig.tight_layout()
    figures.append(fig)
    return figures


def main(argv=None):
    args = parse_args(argv)
    if args.depot:
        return main_depot(args)
    start = time.time()
    results = run_scenarios(args)
    results.to_csv(RESULTS_PATH, index=False)
    print("Wrote", RESULTS_PATH)
    summary = summarize(results)

    print_design_table(summary, args.quantiles)
    rep_capacity = 780.0 if 780.0 in args.capacities else max(args.capacities)
    rep_hours = 8 if 8 in args.hours else args.hours[0]
    print_year_table(results, rep_capacity, args.segments[0], args.factors[0], rep_hours)
    print_value_table(value_of_safety(summary), args.n_years)
    if 95 in args.quantiles:
        print_comparison_table(args)
    print(f"\nRuntime: {time.time() - start:.0f} s")
    return make_plots(summary, args)


if __name__ == "__main__":
    main()
    plt.show()
