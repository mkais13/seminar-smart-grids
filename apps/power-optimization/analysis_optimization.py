import pathlib

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from general import (
    DepotParams,
    draw_random_years,
    evaluate_design,
    median_power,
    optimize_night_power,
    optimize_random_years,
)

DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"
DESIGN_YEAR = 2010
CAPACITY_KWH = 777.0
NIGHT_HOURS = 8
INTERMEDIATE_POWER_KW = 150.0
N_YEARS = 10_000
DESIGN_SEED = 1
COMBINATIONS = [(0, 0.0), (1, 0.5), (1, 1.0), (1, 2.0)]
MAX_OPERATING_HOURS = 24


def design_power(demand_kwh, params: DepotParams) -> float:
    return float(optimize_night_power(demand_kwh, params).power_kw)


def relative_difference_percent(value: float, reference: float) -> float:
    if np.isnan(value) or np.isnan(reference) or reference == 0:
        return float("nan")
    return 100 * (value / reference - 1)


def highest_measured_bus_day() -> pd.Series:
    missions = pd.read_csv(DATASET_DIR / "metaData.csv")
    start = pd.to_datetime(missions["startTime_iso"], utc=True)
    end = pd.to_datetime(missions["endTime_iso"], utc=True)
    bus_days = (
        pd.DataFrame(
            {
                "busNumber": missions["busNumber"],
                "date": start.dt.date,
                "energy_kwh": missions["energyConsumption"] / 3_600_000,
                "operating_hours": (end - start).dt.total_seconds() / 3600,
            }
        )
        .groupby(["busNumber", "date"], as_index=False)
        .sum()
    )
    excluded = bus_days["operating_hours"] > MAX_OPERATING_HOURS
    print(f"Busstage mit mehr als {MAX_OPERATING_HOURS} h Fahrzeit: {excluded.sum()} von {len(bus_days)}")
    bus_days = bus_days[~excluded]
    return bus_days.loc[bus_days["energy_kwh"].idxmax()]


print(f"\n=== Vergleich der Ladeplanungen ({DESIGN_YEAR}, {NIGHT_HOURS} h Nacht) ===")
peak_day = highest_measured_bus_day()
print(
    f"E_max = {peak_day['energy_kwh']:.1f} kWh (Bus {peak_day['busNumber']}, {peak_day['date']}, "
    f"{peak_day['operating_hours']:.1f} h)"
)
profile_df = pd.read_csv(DATASET_DIR / f"daily_demand_{DESIGN_YEAR}.csv")
eval_samples = np.load(DATASET_DIR / f"daily_demand_eval_samples_{DESIGN_YEAR}.npy")
bus_day_demand_df = pd.read_csv(DATASET_DIR / f"bus_day_demand_{DESIGN_YEAR}.csv")


def random_years(column: str) -> np.ndarray:
    candidates = [day.to_numpy() for _, day in bus_day_demand_df.groupby("date")[column]]
    return draw_random_years(candidates, N_YEARS, DESIGN_SEED)


def median_design(demand_kwh: np.ndarray, params: DepotParams) -> float:
    power_kw = median_power(optimize_random_years(demand_kwh, params))
    return power_kw if np.isfinite(power_kw) else float("nan")


years_q90 = random_years("energy_q90_kwh")
years_q95 = random_years("energy_q95_kwh")
rows = []
for count, hours in COMBINATIONS:
    params = DepotParams(CAPACITY_KWH, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
    powers = {
        "einfach": design_power(np.array([peak_day["energy_kwh"]]), params),
        "Durchschnitt": design_power(profile_df["energy_mean_kwh"].to_numpy(), params),
        "q90": median_design(years_q90, params),
        "q95": median_design(years_q95, params),
    }
    for name, power_kw in powers.items():
        row = {"n": count, "t_h": hours, "Planung": name, "P_kw": power_kw}
        if not np.isnan(power_kw):
            evaluation = evaluate_design(power_kw, params, eval_samples, N_YEARS)
            deficit_days = evaluation["mean_deficit_days"]
            row["zu einfach_%"] = relative_difference_percent(power_kw, powers["einfach"])
            row["Jahre mit Defizit_%"] = 100 * evaluation["share_years_with_deficit"]
            row["Defizittage/10a"] = 10 * deficit_days
            row["kWh je Defizittag"] = (
                evaluation["mean_unserved_kwh"] / deficit_days if deficit_days else np.nan
            )
        rows.append(row)
print(pd.DataFrame(rows).round(2).to_string(index=False, na_rep="-"))

print(f"\n=== Einfluss der Prognose ({CAPACITY_KWH:g} kWh, {N_YEARS} Zufallsjahre) ===")
forecasts = {
    "q95 je Fahrt (verwendet)": years_q95,
    "q50 je Fahrt": random_years("energy_q50_kwh"),
    "je Fahrt aus der Verteilung gezogen": draw_random_years(
        list(eval_samples.astype(float)), N_YEARS, DESIGN_SEED
    ),
    "q95, Jahresmitteltemperatur": random_years("energy_q95_mean_temperature_kwh"),
}
rows = []
for name, demand in forecasts.items():
    row = {"Prognose": name, "Jahresbedarf_MWh": demand.sum(axis=0).mean() / 1000}
    for count, hours in COMBINATIONS:
        params = DepotParams(CAPACITY_KWH, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
        row[f"n={count}, {hours:g} h"] = median_design(demand, params)
    rows.append(row)
print(pd.DataFrame(rows).round(1).to_string(index=False, na_rep="-"))

results_df = pd.read_csv(DATASET_DIR / "results.csv")
results_df = results_df[
    (results_df["capacity_kwh"] == CAPACITY_KWH)
    & (results_df["night_hours"] == NIGHT_HOURS)
]
FIGURE_PATH = DATASET_DIR / "figures" / "quantile-tradeoff.pdf"
figure, axis = plt.subplots(figsize=(6.3, 3.0))
for count, hours, label, color, marker in (
    (0, 0.0, "ohne Zwischenladung", "#B5533C", "o"),
    (1, 1.0, "1 × 1 h", "#2F6F6B", "s"),
    (1, 2.0, "1 × 2 h", "#4C72A8", "^"),
):
    line = results_df[
        (results_df["intermediate_count"] == count) & (results_df["intermediate_hours"] == hours)
    ].sort_values("quantile")
    days = 10 * line["mean_deficit_days"]
    axis.plot(days, line["design_power_kw"], marker=marker, color=color, markersize=5, label=label)
    for x, y, quantile in zip(days, line["design_power_kw"], line["quantile"], strict=True):
        offset = (-24, 4) if (count, quantile) == (0, 95) else (5, 4)
        axis.annotate(
            f"{quantile} %", (x, y), xytext=offset, textcoords="offset points", fontsize=8, color=color
        )
axis.set_xscale("log")
axis.set_xticks([1, 2, 5, 10, 20])
axis.xaxis.set_major_formatter(lambda value, _: f"{value:g}")
axis.xaxis.set_minor_formatter(lambda value, _: "")
axis.set(
    xlim=(0.7, 25),
    ylim=(0, 95),
    xlabel="Defizittage in 10 Jahren (logarithmisch)",
    ylabel="Nachtladeleistung $P$ (kW)",
)
axis.spines[["top", "right"]].set_visible(False)
axis.grid(axis="y", color="#e5e5e5", linewidth=0.8)
axis.set_axisbelow(True)
axis.legend(frameon=False, fontsize=8, loc="lower left", bbox_to_anchor=(0, 1), ncol=3)
figure.tight_layout()
FIGURE_PATH.parent.mkdir(exist_ok=True)
figure.savefig(FIGURE_PATH)
print(f"\nGespeichert: {FIGURE_PATH}")
