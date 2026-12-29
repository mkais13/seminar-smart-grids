# ERGEBNIS (Messwerte aus einem Lauf; 8 h Nacht, nan = unzulässig)
# Teil 1 bis 5 rechnen mit EINEM Jahresprofil, dem q95 des Tagesbedarfs je Datum (Verfahren bis
# 29.12.2026). Die Auslegung in main.py nimmt seitdem das Quantil JE FAHRT und den Median aus
# 10000 Zufallsjahren; damit rechnen Teil 6 bis 8.
# Konfigurationen: S780 / S500 = Speicher 780 / 500 kWh ohne Zwischenladung; D780_n1_1h =
# 780 kWh mit einer 1-h-Zwischenladung (150 kW); D500_n2_1h = 500 kWh mit zwei 1-h-Zwischenladungen.
# Die Entscheidung, welche Parameter im Kern bleiben, steht in
# apps/energy-comsumption/scripts/analysis_weather_and_influence.py.
#
# Stand 22.12.2026: Modell aus Kapitel 4 (NGBoost LogNormal/CRPS, Merkmale ohne Passagierzahl
# und Oberleitungsverfügbarkeit, inkl. Monat und Wochentag; Parameter nach erneutem
# Modellvergleich unverändert), Wetter Open-Meteo Modell ERA5, Bootstrap ohne Ausweichregel und
# ohne den Busstag mit mehr als 24 h Fahrzeit (Bus 183, 26.05.2022, 886 kWh). Dieser eine von
# 1129 Busstagen ändert die Leistung kaum, hätte aber die meisten Defizite verursacht
# (777 kWh, 1 x 1 h, Verfahren aus main.py: 22 statt 6 % der Jahre mit Defizit).
#
# 1. Template-Iteration gegen Bisektion: Die Iteration überschießt, weil eine höhere Leistung
#    auch alle vorangehenden Tage mitlädt und sie nie sinkt. Beispiel Bedarf 10, 100, 10, 10, 10
#    bei 1 h: Bisektion 55 kW (mean / h = 28 kW wäre zu wenig), Iteration 82 kW. Auf den
#    q95-Profilen 780 kWh: 80.2 / 79.5 / 80.3 kW (Bisektion, 1996 / 2010 / 2022) gegen
#    81.8 / 82.1 / 81.9 kW (+2.1 / +3.3 / +2.0 %); bei 1000 kWh +1.9 / +0.6 / +4.4 %.
#    Für die Auslegung gilt die Bisektion (garantiert minimal).
#
# 2. Kapazitätsfaktor (Kapazität x2 / x3, ein Segment je Tag; früheres Modell der
#    Zwischenladung), Kapazitäten 534/588/712/777 kWh: Auslegungsleistung 74.3-77.7 kW für JEDE
#    Kapazität (x2: 77.7 / 77.4 / 76.7 / 76.4; x3: 76.2 / 75.8 / 74.8 / 74.3), ohne
#    Defizittage in der Bewertung. Der Faktor lässt den Speicher über mehrere Tage puffern und
#    bildet keine Zwischenladung ab; zu optimistisch, weil die Kapazität nicht die Leistung
#    bestimmt. Das Depotmodell mit realer Kapazität liefert bei 777 kWh 59.5 kW (n=1, 1 h) und
#    40.2 kW (n=2, 1 h); bei 712 kWh 59.8 / 40.4 kW, bei 588 kWh 63.3 / 40.9 kW, bei 534 kWh
#    ist n=1, 1 h unzulässig, n=2, 1 h ergibt 41.2 kW. Ohne Zwischenladung sind
#    777 kWh (79.6 kW) und 712 kWh (83.7 kW) zulässig; bei 712 kWh haben aber 57 % der Jahre ein
#    Defizit, 2022 wäre es unzulässig. Alle Werte für das Auslegungsjahr 2010.
#    Generisches Segmentmodell (aus dem Code entfernt; Zahlen aus dem Lauf vor der Bereinigung,
#    altes Gamma-Modell): Nachtleistung P wurde auf 6 h + 1 h + 1 h aufgeteilt (Ladeanteile
#    0.75 / 0.125 / 0.125). 2 Segmente: 350 kWh unzulässig, 500 kWh 272.0 kW, 600 kWh 172.0 kW,
#    780 kWh 84.3 kW; 3 Segmente: 350 kWh 211.0 kW, 500 kWh 136.0 kW, 600 kWh 89.6 kW, 780 kWh
#    83.0 kW. Es braucht viel zu große Nachtleistungen, weil jede Zwischenladung dieselbe
#    Leistung P statt fester 150 kW hat; das Depotmodell löst es ab.
#
# 3. Subtraktion der Zwischenenergie E = n * 150 kW * t vom Tagesbedarf (dann Ein-Segment-
#    Modell), q95-Profil 2010 (Tagesbedarf 387-701 kWh, Mittel 527), Kapazitäten 534/588/712/
#    777 kWh: 20 von 24 Fällen beidseitig zulässig (Zulässigkeit stimmt in allen 24 überein),
#    davon 16 identisch (0.0 %); 4 weichen um -75.4 bis -79.7 % ab (n=2, t=2 h, E=600 kWh > Tagesbedarf an 292
#    Tagen). Gleichwertig, solange E <= Tagesbedarf; sonst kappt die Subtraktion den Bedarf
#    bei 0 und verschenkt den Überschuss. Das Depotmodell bleibt.
#
# 4. Referenzjahre (kW):        S780    D780_n1_1h  D500_n2_1h   (S500 in allen Jahren unzulässig)
#       1996                    80.16      58.97       41.41
#       2010                    79.46      59.52       41.58
#       2022                    80.32      58.87       41.57
#    Auslegungsjahr ist 2010, gewählt wegen der meisten Eistage (30, 1991-2025). Kein Jahr ist
#    durchgehend maßgebend: Die Jahre unterscheiden sich um höchstens 1.1 % (main.py, bis eine
#    Zwischenladung: 2010 höchstens 0.9 kW bzw. 1.4 % unter dem Höchstwert), etwa so viel wie das
#    Zufallsrauschen des Bootstraps (Std über Seeds bei S780: 0.5 kW).
#
# 5. Einfluss der Bootstrap-Parameter (Seed 42, Änderung gegenüber "current" = Wochentag + Monat
#    +-1, Jahr 2010): weekday_only S780 -0.4 %, D780_n1 +0.7 %, D500_n2 +0.5 %; month_only +0.9 /
#    +2.6 / +2.9 %; unconditioned -1.0 / +0.1 / -0.7 %; constant_temperature -12.8 / -15.1 /
#    -23.1 %. Über alle Jahre: Wochentag/Monat höchstens 4.5 % (month_only, D500_n2, 2022),
#    constant_temperature bis -36.2 % (D500_n2, 2022).
#    Seed-Replikate (Jahr 2010, 5 Seeds, Mittel +- Std): S780 current 79.6 +- 0.5,
#    weekday_only 79.0 +- 0.3, month_only 80.0 +- 0.2, unconditioned 79.1 +- 0.2,
#    constant_temperature 69.4 +- 0.1; D780_n1: 59.1 / 59.3 / 60.6 / 59.6 / 50.3; D500_n2:
#    41.3 / 41.3 / 42.4 / 41.4 / 31.8 (keine unzulässigen Läufe außer S500). Entscheidung
#    |Differenz| > 2 * gepoolte Std: weekday_only ohne echten Effekt; month_only bei D780_n1
#    (+2.6 %) und D500_n2 (+2.7 %) sowie unconditioned bei D780_n1 (+0.9 %) echt, aber klein. Die
#    Temperatur ist mit -12.8 bis -22.9 % (27-53 Std) der stärkste Effekt.
#    => Mit dem Modell aus Kapitel 4 (Monat und Wochentag sind Modellmerkmale) spielt die
#    Wochentag-/Monatsbedingung des Bootstraps für die Auslegung kaum noch eine Rolle.
#
# 6. Rest (im Code geprüft): charging_profile wirkte nur über die Summe (Ladestunden), die Form
#    war egal; extra_capacity_kwh war überall 0. Folge: charging_profile ist durch night_hours
#    ersetzt, extra_capacity_kwh entfällt. Die MIN_POOL-Ausweichregel (betraf 4-5 Daten je
#    Jahr, Sonntage im Januar) ist seit 21.12.2026 entfernt.

# 7. Vergleich der Ladeplanungen (Skriptteil 6; 2010, 8 h Nacht, je 10000 Zufallsjahre). Einfach =
#    höchster gemessener Busstag 745.8 kWh (Bus 183, 31.12.2019) an einem Tag gedeckt; ein Busstag
#    mit mehr als 24 h Fahrzeit (26.05.2022, 886 kWh) ist ausgeschlossen. kW / Jahre mit Defizit,
#    777 kWh:
#                          einfach        Durchschnitt    q90            q95
#      ohne Zwischenl.     93.2 / 12 %    47.8 / 100 %    79.6 / 14 %    83.4 / 12 %
#      1 x 0.5 h           83.8 / 0.3 %   38.2 / 100 %    58.1 / 13 %    60.8 /  7 %
#      1 x 1 h             74.5 /  0 %    28.6 / 100 %    44.8 / 12 %    47.0 /  6 %
#      1 x 2 h             55.7 /  0 %    14.1 /  86 %    22.4 / 12 %    24.0 /  6 %
#    => q95 braucht mit Zwischenladung 28-57 % weniger Leistung als die einfache Planung (ohne
#    11 %), dafür haben 6-7 % der Jahre ein Defizit. Ohne Zwischenladung sind bei 777 kWh nur 60 %
#    der Jahre machbar; alle übrigen scheitern an einem einzigen Busstag (Bus-Datum 21.01.2022,
#    zweite Fahrt ab 23:35 UTC).
#
# 8. Einfluss der Prognose (Skriptteil 7; 777 kWh, ohne / 1 x 1 h, kW): q95 je Fahrt 83.4 / 47.0,
#    q50 63.8 / 37.9, aus der Verteilung gezogen 65.1 / 38.5, q95 mit Jahresmitteltemperatur
#    62.1 / 37.6.

# Aufruf: uv run --no-active --all-packages python analysis_optimization.py
# (Laufzeit unter 1 Minute). Voraussetzung: prepare_optimization_data.py und
# analysis_weather_and_influence.py (apps/energy-comsumption/scripts) sind gelaufen; das zweite
# Skript schreibt die Dateien für Teil 5.
#
# Teile: 1 Template-Iteration gegen Bisektion, 2 Kapazitätsfaktor (verworfenes Modell),
# 3 Subtraktion der Zwischenenergie, 4 Referenzjahre, 5 Einfluss der Bootstrap-Parameter,
# 6 Vergleich mit einfacher Ladeplanung und Durchschnittsprognose, 7 Einfluss der Prognose,
# 8 Abbildung Quantil gegen Risiko (dataset/figures/quantile-tradeoff.pdf; main.py vorher ausführen).

# %%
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
    simulate_storage,
)

# <repo-root>/dataset (diese Datei liegt in <repo-root>/apps/power-optimization)
DATASET_DIR = pathlib.Path(__file__).resolve().parents[2] / "dataset"

REFERENCE_YEARS = [1996, 2010, 2022]
DESIGN_YEAR = 2010  # wie main.py: Auslegung und Auswertung, übrige Jahre nur zum Vergleich
CAPACITIES_KWH = [534.0, 588.0, 712.0, 777.0]  # wie main.py (installierte Kapazität realer Gelenkbusse)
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


def design_and_evaluate(params: DepotParams) -> tuple[float, float]:
    """Auslegungsleistung (q95, Auslegungsjahr) und mittlere Defizittage je Jahr.

    Beide Werte sind nan, wenn die Kombination unzulässig ist.
    """
    power_kw = design_power(load_q95(DATASET_DIR / f"daily_demand_{DESIGN_YEAR}.csv"), params)
    if np.isnan(power_kw):
        return float("nan"), float("nan")
    eval_samples = np.load(DATASET_DIR / f"daily_demand_eval_samples_{DESIGN_YEAR}.npy")
    return power_kw, evaluate_design(power_kw, params, eval_samples)["mean_deficit_days"]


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
print(f"Auslegungsleistung [kW] / mittlere Defizittage je Jahr (Jahr {DESIGN_YEAR})")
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
        power_kw, deficit_days = design_and_evaluate(params)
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

# %% 6: Vergleich der Ladeplanungen (Auslegungsjahr, gleiche Monte-Carlo-Bewertung)
# einfach:       höchster gemessener Busstag E_max muss mit leerem Speicher zu Tagesbeginn an einem
#                Tag gedeckt werden; ohne Zwischenladung ist das P = E_max / h_N. Kein Übertrag aus
#                Vortagen.
# Durchschnitt:  eine Bisektion, Bedarf = Mittelwert der Designsamples je Tag.
# q90, q95:      Verfahren aus main.py: Median aus N_YEARS Zufallsjahren, Quantil je Fahrt.
N_YEARS = 10_000  # wie main.py
DESIGN_SEED = 1  # wie main.py
COMBINATIONS = [(0, 0.0), (1, 0.5), (1, 1.0), (1, 2.0)]
MAX_OPERATING_HOURS = 24  # längere "Busstage" sind Artefakte der Zuordnung über das Startdatum


def highest_measured_bus_day() -> pd.Series:
    """Busstag mit dem höchsten gemessenen Verbrauch (nur Busstage mit höchstens 24 h Fahrzeit)."""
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


print(f"\n=== 6: Vergleich der Ladeplanungen ({DESIGN_YEAR}, {NIGHT_HOURS} h Nacht) ===")
peak_day = highest_measured_bus_day()
print(
    f"E_max = {peak_day['energy_kwh']:.1f} kWh (Bus {peak_day['busNumber']}, {peak_day['date']}, "
    f"{peak_day['operating_hours']:.1f} h)"
)
profile_df = pd.read_csv(DATASET_DIR / f"daily_demand_{DESIGN_YEAR}.csv")
eval_samples = np.load(DATASET_DIR / f"daily_demand_eval_samples_{DESIGN_YEAR}.npy")
bus_day_demand_df = pd.read_csv(DATASET_DIR / f"bus_day_demand_{DESIGN_YEAR}.csv")


def random_years(column: str) -> np.ndarray:
    """N_YEARS Zufallsjahre aus einer Spalte der Busstagbedarfe (gleiche Busstage je Spalte)."""
    candidates = [day.to_numpy() for _, day in bus_day_demand_df.groupby("date")[column]]
    return draw_random_years(candidates, N_YEARS, DESIGN_SEED)


def median_design(demand_kwh: np.ndarray, params: DepotParams) -> float:
    """Median der Nachtleistung aller Zufallsjahre [kW]; nan, wenn nicht machbar."""
    power_kw = median_power(optimize_random_years(demand_kwh, params))
    return power_kw if np.isfinite(power_kw) else float("nan")


years_q90 = random_years("energy_q90_kwh")
years_q95 = random_years("energy_q95_kwh")
rows = []
for capacity in CAPACITIES_KWH:
    for count, hours in COMBINATIONS:
        params = DepotParams(capacity, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
        powers = {
            "einfach": design_power(np.array([peak_day["energy_kwh"]]), params),
            "Durchschnitt": design_power(profile_df["energy_mean_kwh"].to_numpy(), params),
            "q90": median_design(years_q90, params),
            "q95": median_design(years_q95, params),
        }
        for name, power_kw in powers.items():
            row = {"C": capacity, "n": count, "t_h": hours, "Planung": name, "P_kw": power_kw}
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

# %% 7: Einfluss der Prognose (777 kWh): Median der Zufallsjahre bei veränderter Prognose
print(f"\n=== 7: Einfluss der Prognose (777 kWh, {N_YEARS} Zufallsjahre) ===")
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
        params = DepotParams(777.0, NIGHT_HOURS, count, hours, INTERMEDIATE_POWER_KW)
        row[f"n={count}, {hours:g} h"] = median_design(demand, params)
    rows.append(row)
print(pd.DataFrame(rows).round(1).to_string(index=False, na_rep="-"))

# %% 8: Abbildung Quantil je Fahrt gegen Defizittage (aus results.csv, main.py muss gelaufen sein)
results_df = pd.read_csv(DATASET_DIR / "results.csv")
results_df = results_df[
    (results_df["capacity_kwh"] == 777)
    & (results_df["night_hours"] == NIGHT_HOURS)
    & results_df["quantile"].isin([50, 90, 95])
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
        # 90 und 95 % liegen ohne Zwischenladung dicht beieinander: 95 % links beschriften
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
