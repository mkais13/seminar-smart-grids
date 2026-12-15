# ERGEBNIS (Messwerte aus einem Lauf; q95-Bedarf, 8 h Nacht, nan = unzulässig)
# Konfigurationen: S780 / S500 = Speicher 780 / 500 kWh ohne Zwischenladung; D780_n1_1h =
# 780 kWh mit einer 1-h-Zwischenladung (150 kW); D500_n2_1h = 500 kWh mit zwei 1-h-Zwischenladungen.
# Die Entscheidung, welche Parameter im Kern bleiben, steht in
# apps/energy-comsumption/scripts/analysis_weather_and_influence.py.
#
# 1. Template-Iteration gegen Bisektion: Die Iteration überschießt, weil eine höhere Leistung
#    auch alle vorangehenden Tage mitlädt und sie nie sinkt. Beispiel Bedarf 10, 100, 10, 10, 10
#    bei 1 h: Bisektion 55 kW (mean / h = 28 kW wäre zu wenig), Iteration 82 kW. Auf den
#    q95-Profilen 780 kWh: 87.6 / 89.6 / 87.2 kW (Bisektion, 1996 / 2010 / 2022) gegen
#    88.2 / 90.9 / 87.8 kW (+0.7 / +1.4 / +0.7 %); bei 1000 kWh bis +9.6 % (1996: +8.1 %,
#    2010: +9.6 %, 2022: +1.3 %). Für die Auslegung gilt die Bisektion (garantiert minimal).
#
# 2. Kapazitätsfaktor (Kapazität x2 / x3, ein Segment je Tag; früheres Modell der
#    Zwischenladung): Auslegungsleistung 80.5-82.8 kW für JEDE zulässige Kapazität (x3: 350 kWh
#    82.7, 500 kWh 81.9, 600 kWh 81.4, 780 kWh 80.5; x2: 82.8 / 82.4 / 81.8 ab 500 kWh), mit
#    0.15-0.28 Defizittagen je Jahr. Der Faktor lässt den Speicher über mehrere Tage puffern und
#    bildet keine Zwischenladung ab; zu optimistisch, weil die Kapazität nicht die Leistung
#    bestimmt. Das Depotmodell mit realer Kapazität liefert bei 780 kWh 64.3 kW (n=1, 1 h) und
#    45.1 kW (n=2, 1 h); bei 500 / 600 kWh ist n=1, 1 h unzulässig, n=2, 1 h ergibt 50.8 / 45.7 kW.
#    Generisches Segmentmodell (aus dem Code entfernt; Zahlen aus dem Lauf vor der Bereinigung
#    mit demselben Datenstand): Nachtleistung P wurde auf 6 h + 1 h + 1 h aufgeteilt (Ladeanteile
#    0.75 / 0.125 / 0.125). 2 Segmente: 350 kWh unzulässig, 500 kWh 272.0 kW, 600 kWh 172.0 kW,
#    780 kWh 84.3 kW; 3 Segmente: 350 kWh 211.0 kW, 500 kWh 136.0 kW, 600 kWh 89.6 kW, 780 kWh
#    83.0 kW; Defizittage 1.3-1.4 je Jahr (780 kWh: 0.5 bzw. 0.3). Es braucht viel zu große
#    Nachtleistungen, weil jede Zwischenladung dieselbe Leistung P statt fester 150 kW hat; das
#    Depotmodell löst es ab.
#
# 3. Subtraktion der Zwischenenergie E = n * 150 kW * t vom Tagesbedarf (dann Ein-Segment-
#    Modell), q95-Profil 2010: 13 von 24 Fällen beidseitig zulässig (Zulässigkeit stimmt in allen
#    24 überein), davon 9 identisch (0.0 %); 4 weichen um -30.7 bis -35.7 % ab (n=2, t=2 h,
#    E=600 kWh > Tagesbedarf an 231 Tagen). Gleichwertig, solange E <= Tagesbedarf; sonst kappt
#    die Subtraktion den Bedarf bei 0 und verschenkt den Überschuss, während im Depotmodell das
#    erste Segment aus Nachtladung und Übertrag gedeckt werden muss. Das Depotmodell bleibt.
#
# 4. Referenzjahre (kW):        S780    D780_n1_1h  D500_n2_1h   (S500 in allen Jahren unzulässig)
#       1996                    87.55      64.13       48.80
#       2010                    89.57      64.30       50.82
#       2022                    87.22      63.40       48.47
#    2010 ist in jeder zulässigen Konfiguration maßgebend; 1996 und 2022 liegen 0.3-4.6 % darunter
#    (D780_n1: < 1.4 %, S780 / D500_n2: 2.3-4.6 %). Alle drei Jahre bleiben als Liste im Kern.
#
# 5. Einfluss der Bootstrap-Parameter (Seed 42, Änderung gegenüber "current" = Wochentag + Monat
#    +-1, Jahr 2010): weekday_only S780 -4.5 %, D780_n1 -0.1 %, D500_n2 -6.1 %; month_only -4.0 /
#    +1.2 / -5.0 %; unconditioned -5.0 / +0.2 / -6.4 %; constant_temperature -15.2 / -13.8 /
#    -24.8 %. Über alle Jahre bis -8.7 % (D500_n2, 1996); 2022 ist S780 / D500_n2 bei "current"
#    unzulässig (Maximum der Tages-q95 800 kWh > 780 kWh), die Varianten sind zulässig.
#    Seed-Replikate (Jahr 2010, 5 Seeds, Mittel +- Std): S780 current 88.9 +- 0.5 (1 von 5 Läufen
#    unzulässig), weekday_only 85.1 +- 0.8, month_only 84.6 +- 0.3, unconditioned 83.7 +- 0.2,
#    constant_temperature 74.5 +- 0.2; D780_n1: 64.5 / 64.6 / 65.0 / 64.5 / 55.4; D500_n2:
#    50.2 / 46.6 / 47.0 / 46.1 / 36.9. Entscheidung |Differenz| > 2 * gepoolte Std: Wochentag-
#    und Monatsbedingung sind bei S780 und D500_n2 echte Effekte (4-8 %, 5-14 Std), bei D780_n1
#    nur 0.1-0.9 %. Die Temperatur ist mit -14 bis -26 % (38-84 Std) der stärkste Effekt.
#    => Temperatur, Wochentag und Monat bleiben im Bootstrap; "current" ist die konservativste
#    Variante (höchste Leistung, v. a. wegen des Maximums der Tages-q95: 761 gegen 701-754 kWh).
#
# 6. Rest (im Code geprüft): charging_profile wirkte nur über die Summe (Ladestunden), die Form
#    war egal; extra_capacity_kwh war überall 0; der MIN_POOL-Fallback betrifft 4 / 5 / 5 von 365
#    Tagen. Folge: charging_profile ist durch night_hours ersetzt, extra_capacity_kwh entfällt,
#    der MIN_POOL-Fallback bleibt im Bootstrap.

# Aufruf: uv run --no-active --all-packages python analysis_optimization.py
# (Laufzeit unter 1 Minute). Voraussetzung: prepare_optimization_data.py und
# analysis_weather_and_influence.py (apps/energy-comsumption/scripts) sind gelaufen; das zweite
# Skript schreibt die Dateien für Teil 5.
#
# Teile: 1 Template-Iteration gegen Bisektion, 2 Kapazitätsfaktor (verworfenes Modell),
# 3 Subtraktion der Zwischenenergie, 4 Referenzjahre, 5 Einfluss der Bootstrap-Parameter.

# %%
import pathlib

import numpy as np
import pandas as pd
from general import DepotParams, evaluate_design, optimize_night_power, simulate_storage

# <repo-root>/dataset (diese Datei liegt in <repo-root>/apps/power-optimization)
DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"

REFERENCE_YEARS = [1996, 2010, 2022]
CAPACITIES_KWH = [350.0, 500.0, 600.0, 780.0]
NIGHT_HOURS = 8
INTERMEDIATE_POWER_KW = 150.0
DEFICIT_TOLERANCE_KWH = 1e-9
VARIANTS = ["current", "weekday_only", "month_only", "unconditioned", "constant_temperature"]
REPLICATE_SEEDS = [1, 2, 3, 4, 5]
REPLICATE_YEAR = 2010
# Leistungskonfigurationen für Teil 4 und 5: Speicher ohne bzw. mit Zwischenladung
CONFIGURATIONS = {
    "S780": DepotParams(780.0, NIGHT_HOURS),
    "S500": DepotParams(500.0, NIGHT_HOURS),
    "D780_n1_1h": DepotParams(780.0, NIGHT_HOURS, 1, 1.0, INTERMEDIATE_POWER_KW),
    "D500_n2_1h": DepotParams(500.0, NIGHT_HOURS, 2, 1.0, INTERMEDIATE_POWER_KW),
}


def load_q95(path: pathlib.Path) -> np.ndarray:
    """Tagesbedarf (q95) aus einer Bedarfs-CSV."""
    return pd.read_csv(path)["energy_q95_kwh"].to_numpy()


def design_power(demand_kwh, params: DepotParams) -> float:
    """Kleinste Nachtleistung [kW]; nan, wenn unzulässig."""
    return float(optimize_night_power(demand_kwh, params).power_kw)


def design_power_over_years(params: DepotParams) -> tuple[float, float]:
    """Auslegungsleistung (Maximum über die Referenzjahre, q95) und mittlere Defizittage.

    Rückgabe: (Leistung, Defizittage je Jahr im schlechtesten Jahr); beide nan, wenn
    ein Jahr unzulässig ist.
    """
    powers = [
        design_power(load_q95(DATASET_DIR / f"daily_demand_{year}.csv"), params)
        for year in REFERENCE_YEARS
    ]
    if np.isnan(powers).any():
        return float("nan"), float("nan")
    power_kw = max(powers)
    deficit_days = [
        evaluate_design(
            power_kw, params, np.load(DATASET_DIR / f"daily_demand_eval_samples_{year}.npy")
        )["mean_deficit_days"]
        for year in REFERENCE_YEARS
    ]
    return power_kw, max(deficit_days)


def relative_difference_percent(value: float, reference: float) -> float:
    if np.isnan(value) or np.isnan(reference) or reference == 0:
        return float("nan")
    return 100 * (value / reference - 1)


# %% 1: Template-Iteration gegen Bisektion
def iterative_night_power(demand_kwh, params: DepotParams, max_iterations: int = 1000) -> float:
    """Einfache Iteration aus der ursprünglichen Vorlage (nur ohne Zwischenladung).

    Start bei ``P = mean(Bedarf) / h``; solange ein Defizit auftritt, wird ``P`` um das
    Defizit des ersten Defizittags (in Simulationsreihenfolge) geteilt durch ``h`` erhöht.
    ``P`` sinkt nie. Unzulässige Fälle (Bedarf > Kapazität) liefern nan.
    """
    demand = np.asarray(demand_kwh, dtype=float)
    if not optimize_night_power(demand, params).feasible:
        return float("nan")
    night_power_kw = float(np.mean(demand)) / params.night_hours
    for _ in range(max_iterations):
        simulation = simulate_storage(demand, night_power_kw, params)
        deficit_in_order = simulation.deficit_kwh[simulation.order]
        days_with_deficit = np.flatnonzero(deficit_in_order > DEFICIT_TOLERANCE_KWH)
        if days_with_deficit.size == 0:
            break
        night_power_kw += deficit_in_order[days_with_deficit[0]] / params.night_hours
    return night_power_kw


print("=== 1: Template-Iteration gegen Bisektion ===")
# Beispiel mit Spitzentag: Tag 0 lädt schon für Tag 1, daher ist das Minimum kleiner als
# der Sprung der Iteration (mean/h = 28 kW ist zu wenig, die Regel springt auf 82 kW).
peak_demand = [10.0, 100.0, 10.0, 10.0, 10.0]
peak_params = DepotParams(1000.0, 1)
print(
    f"Beispiel Bedarf {peak_demand}, 1 h: Bisektion "
    f"{design_power(peak_demand, peak_params):.1f} kW, "
    f"Iteration {iterative_night_power(peak_demand, peak_params):.1f} kW"
)
rows = []
for capacity in (780.0, 1000.0):
    for year in REFERENCE_YEARS:
        demand = load_q95(DATASET_DIR / f"daily_demand_{year}.csv")
        params = DepotParams(capacity, NIGHT_HOURS)
        bisection_kw = design_power(demand, params)
        iteration_kw = iterative_night_power(demand, params)
        rows.append(
            {
                "C": capacity,
                "year": year,
                "bisection_kw": bisection_kw,
                "iteration_kw": iteration_kw,
                "overshoot_%": relative_difference_percent(iteration_kw, bisection_kw),
            }
        )
print(f"\nq95-Profile, {NIGHT_HOURS} h Nacht, ohne Zwischenladung (nan = unzulässig):")
print(pd.DataFrame(rows).round(2).to_string(index=False))

# %% 2: Kapazitätsfaktor (verworfenes Modell: Kapazität mal Faktor, ein Segment je Tag)
# Der Faktor erlaubt, über mehrere Tage bis zur vergrößerten Kapazität zu puffern; das ist
# zu optimistisch. Zum Vergleich das Depotmodell mit realer Kapazität.
print(f"\n=== 2: Kapazitätsfaktor gegen Depotmodell ({NIGHT_HOURS} h, q95) ===")
print("Auslegungsleistung [kW] / mittlere Defizittage je Jahr (schlechtestes Jahr)")
rows = []
for capacity in CAPACITIES_KWH:
    row = {"C": capacity}
    variants = {
        "factor x1": DepotParams(capacity, NIGHT_HOURS),
        "factor x2": DepotParams(capacity * 2, NIGHT_HOURS),
        "factor x3": DepotParams(capacity * 3, NIGHT_HOURS),
        "depot n=1, 1h": DepotParams(capacity, NIGHT_HOURS, 1, 1.0, INTERMEDIATE_POWER_KW),
        "depot n=2, 1h": DepotParams(capacity, NIGHT_HOURS, 2, 1.0, INTERMEDIATE_POWER_KW),
    }
    for name, params in variants.items():
        power_kw, deficit_days = design_power_over_years(params)
        row[name] = "nicht machbar" if np.isnan(power_kw) else f"{power_kw:.1f} / {deficit_days:.2f}"
    rows.append(row)
print(pd.DataFrame(rows).to_string(index=False))

# %% 3: Depotmodell gegen Subtraktion der Zwischenenergie vom Tagesbedarf
# Vereinfachung: Zwischenenergie E = n * 150 kW * t vom Tagesbedarf abziehen (nicht unter 0)
# und das Ein-Segment-Modell rechnen.
SUBTRACTION_YEAR = 2010
demand = load_q95(DATASET_DIR / f"daily_demand_{SUBTRACTION_YEAR}.csv")
print(f"\n=== 3: Depotmodell vs. Subtraktion (q95-Profil {SUBTRACTION_YEAR}, {NIGHT_HOURS} h) ===")
print(f"Tagesbedarf: min {demand.min():.1f}, Mittel {demand.mean():.1f}, max {demand.max():.1f} kWh")
rows = []
for capacity in CAPACITIES_KWH:
    for count in (1, 2):
        for hours in (0.5, 1.0, 2.0):
            energy_kwh = count * INTERMEDIATE_POWER_KW * hours
            depot_kw = design_power(
                demand, DepotParams(capacity, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
            )
            subtract_kw = design_power(
                np.maximum(0.0, demand - energy_kwh), DepotParams(capacity, NIGHT_HOURS)
            )
            rows.append(
                {
                    "C": capacity,
                    "n": count,
                    "t_h": hours,
                    "E_kwh": energy_kwh,
                    "depot_kw": depot_kw,
                    "subtract_kw": subtract_kw,
                    "diff_%": relative_difference_percent(subtract_kw, depot_kw),
                    "days_E>demand": int(np.sum(energy_kwh > demand)),
                }
            )
comparison_df = pd.DataFrame(rows).round(2)
print(comparison_df.to_string(index=False))
both_feasible = comparison_df.dropna(subset=["depot_kw", "subtract_kw"])
print(
    f"\nBeide zulässig: {len(both_feasible)} von {len(comparison_df)}; identisch (|Abw.| < 0.05 %): "
    f"{int((both_feasible['diff_%'].abs() < 0.05).sum())}; "
    f"größte |Abweichung| {both_feasible['diff_%'].abs().max():.1f} %"
)
print(
    "Zulässigkeit unterschiedlich in:",
    int((comparison_df["depot_kw"].isna() != comparison_df["subtract_kw"].isna()).sum()),
    "Fällen",
)

# %% 4: Referenzjahre
print("\n=== 4: Referenzjahre (q95, Auslegungsleistung [kW]) ===")
year_df = pd.DataFrame(
    {
        year: {
            name: design_power(load_q95(DATASET_DIR / f"daily_demand_{year}.csv"), params)
            for name, params in CONFIGURATIONS.items()
        }
        for year in REFERENCE_YEARS
    }
).T
print(year_df.round(2).to_string())
# nan (unzulässig) wird übersprungen; Konfigurationen ohne zulässiges Jahr -> "keines"
binding_year = {
    name: (column.idxmax() if column.notna().any() else "keines") for name, column in year_df.items()
}
print("\nMaßgebendes Jahr je Konfiguration:", binding_year)
print("Abweichung je Jahr zum Maximum [%]:")
print((100 * (year_df / year_df.max() - 1)).round(2).to_string())

# %% 5a: Einfluss der Bootstrap-Parameter je Referenzjahr (Seed 42)
print("\n=== 5a: Auslegungsleistung [kW] je Bootstrap-Variante ===")
rows = []
for year in REFERENCE_YEARS:
    for variant in VARIANTS:
        demand = load_q95(DATASET_DIR / f"analysis_bootstrap_{variant}_{year}.csv")
        rows.append(
            {
                "year": year,
                "variant": variant,
                **{name: design_power(demand, params) for name, params in CONFIGURATIONS.items()},
            }
        )
power_df = pd.DataFrame(rows).set_index(["year", "variant"])
print(power_df.round(2).to_string())

relative_df = power_df.copy()
for (year, variant), row in power_df.iterrows():
    for name in CONFIGURATIONS:
        relative_df.loc[(year, variant), name] = relative_difference_percent(
            row[name], power_df.loc[(year, "current"), name]
        )
print("\nRelative Abweichung zur Variante current [%] (nan = unzulässig):")
print(relative_df.round(2).to_string())
print("\nMaximale |Abweichung| je Variante und Konfiguration [%] (alle Jahre):")
print(relative_df.abs().groupby(level="variant").max().round(2).to_string())

# %% 5b: Seed-Replikate (Jahr 2010): Seed-Rauschen gegen Variantenunterschied
print(f"\n=== 5b: Seed-Replikate {REPLICATE_YEAR}, Seeds {REPLICATE_SEEDS} ===")
metric_rows = []
for variant in VARIANTS:
    for seed in REPLICATE_SEEDS:
        demand = load_q95(
            DATASET_DIR / f"analysis_seed_{variant}_{REPLICATE_YEAR}_seed{seed}.csv"
        )
        metric_rows.append(
            {
                "variant": variant,
                "seed": seed,
                "mean_q95": float(demand.mean()),
                "max_q95": float(demand.max()),
                **{name: design_power(demand, params) for name, params in CONFIGURATIONS.items()},
            }
        )
metric_names = ["mean_q95", "max_q95", *CONFIGURATIONS]
grouped = pd.DataFrame(metric_rows).groupby("variant", sort=False)
mean_df = grouped[metric_names].mean()  # nan-Läufe (unzulässig): nur zulässige Läufe
std_df = grouped[metric_names].std()
print("\nMittel über Seeds (nur zulässige Läufe):")
print(mean_df.round(2).to_string())
print("\nStd über Seeds:")
print(std_df.round(2).to_string())
print("\nAnzahl unzulässiger Läufe (von", len(REPLICATE_SEEDS), "):")
print(grouped[list(CONFIGURATIONS)].agg(lambda column: int(column.isna().sum())).to_string())

print("\nUnterschied zu current (|Differenz| > 2 * gepoolte Std -> echter Effekt):")
decision_rows = []
for variant in VARIANTS[1:]:
    for metric in metric_names:
        difference = mean_df.loc[variant, metric] - mean_df.loc["current", metric]
        pooled_std = np.sqrt(
            (std_df.loc[variant, metric] ** 2 + std_df.loc["current", metric] ** 2) / 2
        )
        decision_rows.append(
            {
                "variant": variant,
                "metric": metric,
                "diff": difference,
                "diff_%": 100 * difference / mean_df.loc["current", metric],
                "pooled_std": pooled_std,
                "diff/std": difference / pooled_std if pooled_std > 0 else np.nan,
                "real_effect": bool(abs(difference) > 2 * pooled_std),
            }
        )
print(pd.DataFrame(decision_rows).round(2).to_string(index=False))
