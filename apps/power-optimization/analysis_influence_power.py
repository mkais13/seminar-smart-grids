"""Auslegungsleistung der Einfluss-Varianten (Teile B, C, D der Parameter-Relevanzanalyse).

Liest
- ``dataset/analysis_bootstrap_<variante>_<jahr>.csv`` (geschrieben von
  ``apps/energy-comsumption/scripts/analysis_influence_parameters.py``) und
- ``dataset/daily_demand_<jahr>.csv`` (von ``prepare_optimization_data.py``)
und berechnet mit ``general.optimize_charging_power`` die Auslegungsleistung für vier
Konfigurationen. Es wird nichts an der Pipeline geändert.

B: Bootstrap-Varianten je Referenzjahr, relative Abweichung zur aktuellen Variante.
C: Referenzjahre 1996/2010/2022 im Vergleich (welches Jahr ist maßgebend).
D: Depotmodell (Segmente mit fester Zwischenladung) gegen die Vereinfachung
   "Zwischenladeenergie vom Tagesbedarf abziehen, dann Ein-Segment-Modell".

Aufruf: ``uv run --no-active --all-packages python analysis_influence_power.py``
"""

import pathlib

import numpy as np
import pandas as pd
from general import StorageParams, depot_intermediate_params, optimize_charging_power

# <repo-root>/dataset (diese Datei liegt in <repo-root>/apps/power-optimization)
DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"

REFERENCE_YEARS = [1996, 2010, 2022]
VARIANTS = ["current", "weekday_only", "month_only", "unconditioned", "constant_temperature"]
NIGHT_HOURS = 8
INTERMEDIATE_POWER_KW = 150.0
CONFIGURATIONS = {
    "S780": lambda: StorageParams(780.0),
    "S500": lambda: StorageParams(500.0),
    "D780_n1_1h": lambda: depot_intermediate_params(780, NIGHT_HOURS, 1, 1.0),
    "D500_n2_1h": lambda: depot_intermediate_params(500, NIGHT_HOURS, 2, 1.0),
}
# Teil D
CAPACITIES_KWH = [350.0, 500.0, 600.0, 780.0]
INTERMEDIATE_COUNTS = [1, 2]
INTERMEDIATE_HOURS = [0.5, 1.0, 2.0]
D_YEAR = 2010
DEFICIT_TOLERANCE_KWH = 1e-9


def design_power(demand_kwh, params: StorageParams) -> float:
    """Auslegungsleistung [kW]; nan, wenn unzulässig."""
    return float(optimize_charging_power(demand_kwh, params).power_kw)


def format_power(value: float) -> str:
    return "unzulässig" if np.isnan(value) else f"{value:.2f}"


def relative_difference_percent(value: float, reference: float) -> float:
    if np.isnan(value) or np.isnan(reference) or reference == 0:
        return float("nan")
    return 100 * (value / reference - 1)


# %% B: Bootstrap-Varianten
print("=== B: Auslegungsleistung [kW] je Bootstrap-Variante ===")
rows = []
for year in REFERENCE_YEARS:
    for variant in VARIANTS:
        path = DATASET_DIR / f"analysis_bootstrap_{variant}_{year}.csv"
        demand = pd.read_csv(path)["energy_q95_kwh"].to_numpy()
        row = {"year": year, "variant": variant}
        for name, build in CONFIGURATIONS.items():
            row[name] = design_power(demand, build())
        rows.append(row)
power_df = pd.DataFrame(rows).set_index(["year", "variant"])
print(power_df.round(2).to_string())

print("\nRelative Abweichung zur Variante current [%] (nan = unzulässig):")
relative_df = power_df.copy()
for (year, variant), row in power_df.iterrows():
    for name in CONFIGURATIONS:
        relative_df.loc[(year, variant), name] = relative_difference_percent(
            row[name], power_df.loc[(year, "current"), name]
        )
print(relative_df.round(2).to_string())
print("\nMaximale |Abweichung| je Variante über alle Jahre und Konfigurationen [%]:")
print(relative_df.abs().groupby(level="variant").max().max(axis=1).round(2).to_string())
print("Maximale |Abweichung| je Variante und Konfiguration [%] (alle Jahre):")
print(relative_df.abs().groupby(level="variant").max().round(2).to_string())

# %% C: Referenzjahre
print("\n=== C: Referenzjahre (daily_demand_<jahr>.csv, demand_kwh = q95) ===")
year_rows = {}
for year in REFERENCE_YEARS:
    demand = pd.read_csv(DATASET_DIR / f"daily_demand_{year}.csv")["demand_kwh"].to_numpy()
    year_rows[year] = {name: design_power(demand, build()) for name, build in CONFIGURATIONS.items()}
year_df = pd.DataFrame(year_rows).T
print(year_df.round(2).to_string())
# nan (unzulässig) wird übersprungen; Konfigurationen ohne zulässiges Jahr -> "keines"
binding_year = {
    name: (column.idxmax() if column.notna().any() else "keines") for name, column in year_df.items()
}
maximum = year_df.max()
print("\nMaßgebendes Jahr je Konfiguration:", binding_year)
print("Abweichung je Jahr zum Maximum [%]:")
print((100 * (year_df / maximum - 1)).round(2).to_string())

# %% D: Depotmodell vs. Subtraktions-Vereinfachung
print(f"\n=== D: Depotmodell vs. Subtraktion (q95-Profil {D_YEAR}, {NIGHT_HOURS} h Nacht) ===")
demand = pd.read_csv(DATASET_DIR / f"daily_demand_{D_YEAR}.csv")["demand_kwh"].to_numpy()
print(
    f"Tagesbedarf: min {demand.min():.1f}, Mittel {demand.mean():.1f}, max {demand.max():.1f} kWh"
)
rows = []
for capacity in CAPACITIES_KWH:
    for count in INTERMEDIATE_COUNTS:
        for hours in INTERMEDIATE_HOURS:
            energy_kwh = count * INTERMEDIATE_POWER_KW * hours
            segments = count + 1
            full = optimize_charging_power(
                demand, depot_intermediate_params(capacity, NIGHT_HOURS, count, hours)
            )
            reduced_demand = np.maximum(0.0, demand - energy_kwh)
            simple = optimize_charging_power(
                reduced_demand,
                depot_intermediate_params(capacity, NIGHT_HOURS, 0, 1.0),
            )
            rows.append(
                {
                    "C": capacity,
                    "n": count,
                    "t_h": hours,
                    "E_kwh": energy_kwh,
                    "depot_kw": full.power_kw,
                    "subtract_kw": simple.power_kw,
                    "diff_%": relative_difference_percent(simple.power_kw, full.power_kw),
                    "depot_infeasible_days": 0 if full.feasible else len(full.infeasible_days),
                    "subtract_infeasible_days": 0
                    if simple.feasible
                    else len(simple.infeasible_days),
                    "days_E>demand/k": int(np.sum(energy_kwh > demand / segments)),
                    "days_E>demand": int(np.sum(energy_kwh > demand)),
                    "days_demand/k>C": int(np.sum(demand / segments > capacity)),
                    "days_demand-E>C": int(np.sum(demand - energy_kwh > capacity)),
                }
            )
comparison_df = pd.DataFrame(rows)
comparison_df["depot_kw"] = comparison_df["depot_kw"].round(2)
comparison_df["subtract_kw"] = comparison_df["subtract_kw"].round(2)
comparison_df["diff_%"] = comparison_df["diff_%"].round(1)
print(comparison_df.to_string(index=False))
both_feasible = comparison_df.dropna(subset=["depot_kw", "subtract_kw"])
print(
    f"\nBeide zulässig: {len(both_feasible)} von {len(comparison_df)}; "
    f"|Abweichung| Median {both_feasible['diff_%'].abs().median():.1f} %, "
    f"max {both_feasible['diff_%'].abs().max():.1f} %"
)
print(
    "Nur Depot zulässig:",
    int((comparison_df["depot_kw"].notna() & comparison_df["subtract_kw"].isna()).sum()),
    "| nur Subtraktion zulässig:",
    int((comparison_df["depot_kw"].isna() & comparison_df["subtract_kw"].notna()).sum()),
    "| beide unzulässig:",
    int((comparison_df["depot_kw"].isna() & comparison_df["subtract_kw"].isna()).sum()),
)

# %% B2: Seed-Replikate (Jahr 2010): Seed-Rauschen gegen Variantenunterschied
REPLICATE_SEEDS = [1, 2, 3, 4, 5]
REPLICATE_YEAR = 2010
print(f"\n=== B2: Seed-Replikate {REPLICATE_YEAR}, Seeds {REPLICATE_SEEDS} ===")
metric_rows = []
for variant in VARIANTS:
    for seed in REPLICATE_SEEDS:
        path = DATASET_DIR / f"analysis_seed_{variant}_{REPLICATE_YEAR}_seed{seed}.csv"
        demand = pd.read_csv(path)["energy_q95_kwh"].to_numpy()
        row = {
            "variant": variant,
            "seed": seed,
            "mean_q95": float(demand.mean()),
            "max_q95": float(demand.max()),
        }
        for name, build in CONFIGURATIONS.items():
            row[name] = design_power(demand, build())
        metric_rows.append(row)
replicate_df = pd.DataFrame(metric_rows)
metric_names = ["mean_q95", "max_q95", *CONFIGURATIONS]
grouped = replicate_df.groupby("variant", sort=False)
mean_df = grouped[metric_names].mean()  # nan-Läufe (unzulässig) -> nur zulässige Läufe
std_df = grouped[metric_names].std()
infeasible_df = grouped[list(CONFIGURATIONS)].agg(lambda column: int(column.isna().sum()))
print("\nMittel über Seeds (nur zulässige Läufe):")
print(mean_df.round(2).to_string())
print("\nStd über Seeds:")
print(std_df.round(2).to_string())
print("\nAnzahl unzulässiger Läufe (von", len(REPLICATE_SEEDS), "):")
print(infeasible_df.to_string())

print("\nUnterschied zu current und Entscheidung (|Differenz| > 2 * gepoolte Std -> echt):")
decision_rows = []
for variant in VARIANTS[1:]:
    for metric in metric_names:
        difference = mean_df.loc[variant, metric] - mean_df.loc["current", metric]
        pooled_std = np.sqrt((std_df.loc[variant, metric] ** 2 + std_df.loc["current", metric] ** 2) / 2)
        decision_rows.append(
            {
                "variant": variant,
                "metric": metric,
                "diff": difference,
                "diff_%": 100 * difference / mean_df.loc["current", metric],
                "pooled_std": pooled_std,
                "std_%": 100 * pooled_std / mean_df.loc["current", metric],
                "diff/std": difference / pooled_std if pooled_std > 0 else np.nan,
                "real_effect": bool(abs(difference) > 2 * pooled_std),
            }
        )
print(pd.DataFrame(decision_rows).round(2).to_string(index=False))
