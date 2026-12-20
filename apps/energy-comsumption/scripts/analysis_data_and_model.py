# Übersicht über Daten und Modell (nur zum Verständnis, die Pipeline braucht dieses Skript nicht).
#
# Reihenfolge: prepare_optimization_data.py zuerst ausführen (Teil G liest dessen Ausgabe).
#
# ERGEBNIS (Messwerte aus einem Lauf, ca. 40 s)
#
# Daten (Teile A-C): 1409 Fahrten, 1129 Busstage (Bus x Datum), Zeitraum 2019-04-30 bis
#   2022-12-10; im Mittel 1.25 Fahrten je Busstag (max. 3). Je Wochentag 68 (So) bis 190 (Di)
#   Busstage. Das Wochenende fährt weiter je Fahrt: mittlere Strecke Sa 179 km, So 228 km gegen
#   130-148 km an Werktagen (Fahrzeit entsprechend 11.4 / 14.5 h gegen 8.4-9.7 h). Strecke und
#   Fahrzeit sind fast kollinear (r = 0.993, 25 Ausreißer jenseits 3 Std. der Residuen).
#
# Modell (Teil D1, Gamma-NGBoost, Merkmale TRAINING_COLUMNS, Testsplit 25 %):
#   Fahrt: MAE 17.0 kWh, 95-%-Quantil deckt 95.2 % der Testfahrten ab.
#   Busstag (Summe der Testfahrten): MAE 17.6 kWh bei 246 kWh Mittel (334 Busstage); nur
#   vollständig im Test liegende Busstage (225): MAE 21.9 kWh.
#
# Geschwindigkeitsvariante (Teil D2, roadTime durch speed_kmh ersetzt, gleicher Split,
#   konforme 95-%-Abdeckung): schlechter. MAE 17.68 gegen 16.04 kWh, NLL 4.54 gegen 4.38,
#   Abdeckung 0.924 gegen 0.963. Deshalb bleibt TRAINING_COLUMNS im Einsatz; die Variante
#   (add_speed_feature, train_ngboost_model_optimization.py) wurde entfernt.
#
# Validierung des Bootstraps (Teil F, 500 Ziehungen je historischem Datum): Der Bootstrap
#   liegt über der Historie, also konservativ. Alle Wochentage: Mittel 316 gegen 297 kWh
#   (+6 %), q95 574 gegen 507 kWh (+13 %); Fahrten je Busstag stimmen (1.2 gegen 1.2).
#   Grund: Die Historie ist eine einzelne Realisierung, der Bootstrap zieht zusätzlich je
#   Fahrt aus der Vorhersageverteilung (zusätzliche Streuung). Größte Abweichung am Sonntag
#   (q95 664 gegen 593 kWh), kleinste am Samstag (599 gegen 587 kWh).
#
# Bedarfsprofile (Teil G): mittleres q95 564 / 562 / 543 kWh je Tag in 1996 / 2010 / 2022,
#   Maximum der Tages-q95 743 / 772 / 755 kWh (Mitteltemperatur 8.8 / 9.0 / 11.2 Grad C).

# %%
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.metadata import (
    ROAD_TIME_COLUMN_NAME,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
)
from energy_consumption.optimization_data import (
    DATASET_DIR,
    add_bus_days,
    bootstrap_daily_energy,
    load_model_data_with_dates,
    load_zurich_daily_weather,
    train_mission_model,
)
from sklearn.model_selection import train_test_split

REFERENCE_YEARS = [1996, 2010, 2022]
QUANTILE = 0.95
N_VALIDATION_DRAWS = 500  # Bootstrap-Ziehungen je Datum in der Validierung (Teil F)
WEEKDAY_NAMES = ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]
WEEKDAY_TYPE = pd.CategoricalDtype(WEEKDAY_NAMES, ordered=True)

# %% A: Laden
prepared_df, missions_df = load_model_data_with_dates()
missions_df["distance_km"] = missions_df["drivenDistance"] / 1000
missions_df["road_time_h"] = missions_df["roadTime"] / 3600
missions_df["temperature_c"] = missions_df["temperature_ambient_mean"] - 273.15
missions_df["weekday_name"] = pd.Categorical.from_codes(missions_df["weekday"], dtype=WEEKDAY_TYPE)
bus_days_df = add_bus_days(missions_df)
bus_days_df["weekday_name"] = pd.Categorical.from_codes(bus_days_df["weekday"], dtype=WEEKDAY_TYPE)

print("Number of missions:", len(missions_df))
print("Period:", missions_df["date"].min().date(), "to", missions_df["date"].max().date())
print("Number of bus-days:", len(bus_days_df))
print("Missions per bus-day:")
print(bus_days_df["n_missions"].describe().round(3).to_string())

# %% B: Streuung von Strecke, Fahrzeit und Temperatur je Wochentag und Monat
value_columns = ["distance_km", "road_time_h", "temperature_c"]
for group in (["weekday_name"], ["month"], ["weekday_name", "month"]):
    spread_df = missions_df.groupby(group, observed=True)[value_columns].agg(
        ["count", "mean", "std", "var"]
    )
    print(f"\nSpread per {' x '.join(group)}:")
    print(spread_df.round(3).to_string())

# Plausibilitätsprüfung: wie viele Fahrten macht ein Bus pro Tag?
missions_per_weekday = bus_days_df.groupby("weekday_name", observed=True)["n_missions"]
missions_per_day_df = pd.concat(
    [
        missions_per_weekday.agg(bus_days="count", mean="mean"),
        pd.crosstab(bus_days_df["weekday_name"], bus_days_df["n_missions"], normalize="index")
        .add_prefix("share_")
        .add_suffix("_missions"),
    ],
    axis=1,
)
print("\nMissions per bus-day per weekday:")
print(missions_per_day_df.round(3).to_string())

# %% C: Strecke vs. Fahrzeit
# Lineare Regression nur zur Anzeige; Ausreißer (> 3 Std. der Residuen) werden gemeldet.
fig, ax = plt.subplots(figsize=(8, 6))
for index, name in enumerate(WEEKDAY_NAMES):
    subset = missions_df[missions_df["weekday_name"] == name]
    ax.scatter(
        subset["distance_km"],
        subset["road_time_h"],
        color=plt.get_cmap("tab10")(index),
        s=10,
        alpha=0.6,
        label=name,
    )
slope, intercept = np.polyfit(missions_df["distance_km"], missions_df["road_time_h"], 1)
x_line = np.array([missions_df["distance_km"].min(), missions_df["distance_km"].max()])
ax.plot(x_line, slope * x_line + intercept, "k--", label="Regression")
ax.set(xlabel="Distance [km]", ylabel="Road time [h]", title="Distance vs. road time")
ax.legend()
plt.tight_layout()
plt.show()

residuals = missions_df["road_time_h"] - (slope * missions_df["distance_km"] + intercept)
print(f"Outliers beyond 3 std of residual: {int((np.abs(residuals) > 3 * residuals.std()).sum())}")
correlation = missions_df["distance_km"].corr(missions_df["road_time_h"])
print("Correlation distance vs. road time:", round(correlation, 3))

# %% D1: Modellgüte auf dem Testsplit (Gamma-NGBoost, Merkmale TRAINING_COLUMNS)
features = prepared_df[TRAINING_COLUMNS]
targets = prepared_df[TARGET_COLUMN_NAME]
features_train, features_test, targets_train, targets_test = train_test_split(
    features, targets, random_state=42
)
test_model = train_mission_model(features_train, targets_train)
test_dist = test_model.pred_dist(features_test).dist
actual = targets_test.to_numpy()
predicted = np.asarray(test_dist.mean())
print("Mission level: test MAE [kWh]:", round(float(np.mean(np.abs(actual - predicted))), 3))
print(
    f"Mission level: test coverage of {QUANTILE:.0%} quantile:",
    round(float(np.mean(actual <= test_dist.ppf(QUANTILE))), 3),
)

# Tagesebene: Summe der Testfahrten je Busstag (mittlere Vorhersage vs. Ist)
daily_test_df = (
    pd.DataFrame(
        {
            "bus_day": missions_df.loc[features_test.index, "bus_day"].to_numpy(),
            "actual": actual,
            "predicted": predicted,
        }
    )
    .groupby("bus_day")
    .agg(actual=("actual", "sum"), predicted=("predicted", "sum"), n_test=("actual", "size"))
)
daily_test_df["n_all"] = bus_days_df.loc[daily_test_df.index, "n_missions"]
complete_df = daily_test_df[daily_test_df["n_test"] == daily_test_df["n_all"]]
print(
    "Daily level (sum of test missions per bus-day): MAE [kWh]:",
    round(float((daily_test_df["actual"] - daily_test_df["predicted"]).abs().mean()), 3),
    f"({len(daily_test_df)} bus-days, mean actual {daily_test_df['actual'].mean():.1f} kWh)",
)
print(
    "Daily level (bus-days fully in test set): MAE [kWh]:",
    round(float((complete_df["actual"] - complete_df["predicted"]).abs().mean()), 3),
    f"({len(complete_df)} bus-days)",
)

# %% D2: Geschwindigkeitsvariante (roadTime durch speed_kmh ersetzt) gegen TRAINING_COLUMNS
# Gleicher Split wie oben, Trainingsdaten noch einmal in Fit (75 %) und Kalibrierung (25 %)
# geteilt; Abdeckung des 95-%-Intervalls mit konformer Korrektur auf der Kalibrierung.
prepared_with_speed_df = prepared_df.assign(
    speed_kmh=prepared_df["drivenDistance"] / 1000 / (prepared_df[ROAD_TIME_COLUMN_NAME] / 3600)
)
speed_columns = [c for c in TRAINING_COLUMNS if c != ROAD_TIME_COLUMN_NAME] + ["speed_kmh"]


def compare_feature_set(columns: list[str]) -> dict:
    """MAE, NLL und konforme 95-%-Abdeckung (Test) für ein Merkmalset."""
    x_train, x_test, y_train, y_test = train_test_split(
        prepared_with_speed_df[columns], targets, random_state=42
    )
    x_fit, x_cal, y_fit, y_cal = train_test_split(x_train, y_train, test_size=0.25, random_state=42)
    model = train_mission_model(x_fit, y_fit)
    test_dist = model.pred_dist(x_test).dist
    cal_dist = model.pred_dist(x_cal).dist
    y_actual, y_calibration = y_test.to_numpy(), y_cal.to_numpy()
    # Abstand jedes Kalibrierwerts zum 95-%-Intervall, daraus die konforme Aufweitung
    scores = np.maximum.reduce(
        (
            cal_dist.ppf(0.025) - y_calibration,
            y_calibration - cal_dist.ppf(0.975),
            np.zeros_like(y_calibration),
        )
    )
    rank = int(np.ceil((len(scores) + 1) * 0.95))
    adjustment = np.sort(np.append(scores, np.inf))[rank - 1]
    lower = np.maximum(0, test_dist.ppf(0.025) - adjustment)
    upper = test_dist.ppf(0.975) + adjustment
    return {
        "MAE (kWh)": np.mean(np.abs(y_actual - np.asarray(test_dist.mean()))),
        "NLL": -np.mean(test_dist.logpdf(y_actual)),
        "95% coverage (conformal)": np.mean((y_actual >= lower) & (y_actual <= upper)),
    }


feature_set_comparison = {
    "TRAINING_COLUMNS (roadTime)": compare_feature_set(TRAINING_COLUMNS),
    "speed variant (speed_kmh)": compare_feature_set(speed_columns),
}
print("\nGamma: feature sets (same split):")
print(pd.DataFrame(feature_set_comparison).T.round(3).to_string())

# %% F: Validierung des Bootstraps gegen die historischen Busstage
# Bootstrap für genau die historischen Daten (Zürcher Tagesmitteltemperatur), verglichen
# je Wochentag: Mittel und 95-%-Quantil der Tagesenergie je Busstag sowie Fahrten je Busstag.
final_model = train_mission_model(features, targets)
weather_mean_c = load_zurich_daily_weather()["temperature_2m_mean"]
mission_order = np.argsort(missions_df["bus_day"].to_numpy(), kind="stable")
historical_dates = pd.DatetimeIndex(sorted(bus_days_df["date"].unique()))
historical_dates = historical_dates[historical_dates.isin(weather_mean_c.index)]
bootstrap = bootstrap_daily_energy(
    final_model,
    features.to_numpy()[mission_order],
    bus_days_df["n_missions"].to_numpy(),
    bus_days_df["weekday"].to_numpy(),
    bus_days_df["month"].to_numpy(),
    historical_dates,
    weather_mean_c.reindex(historical_dates).to_numpy(),
    np.random.default_rng(42),
    N_VALIDATION_DRAWS,
)
sampled_weekday = historical_dates.day_of_week.to_numpy()
sampled_missions = bus_days_df["n_missions"].to_numpy()[bootstrap.drawn_bus_days].mean(axis=1)


def compare_with_history(history_df: pd.DataFrame, is_sampled: np.ndarray) -> dict:
    """Historische Busstage (``history_df``) gegen die Bootstrap-Tage ``is_sampled``."""
    sampled = bootstrap.daily_samples[is_sampled].ravel()
    return {
        "hist_mean": history_df["energy_kwh"].mean(),
        "boot_mean": sampled.mean(),
        "hist_q95": history_df["energy_kwh"].quantile(QUANTILE),
        "boot_q95": np.quantile(sampled, QUANTILE),
        "hist_missions": history_df["n_missions"].mean(),
        "boot_missions": sampled_missions[is_sampled].mean(),
    }


validation = {
    name: compare_with_history(
        bus_days_df[bus_days_df["weekday"] == weekday], sampled_weekday == weekday
    )
    for weekday, name in enumerate(WEEKDAY_NAMES)
}
validation["alle"] = compare_with_history(bus_days_df, np.ones(len(historical_dates), dtype=bool))
print("\nValidation (historical dates): historical bus-days vs. bootstrap [kWh]:")
print(pd.DataFrame(validation).T.round(1).to_string())

# %% G: Bedarfsprofile der Referenzjahre (Ausgabe von prepare_optimization_data.py)
fig, ax = plt.subplots(figsize=(12, 5))
for year in REFERENCE_YEARS:
    demand_df = pd.read_csv(DATASET_DIR / f"daily_demand_{year}.csv", parse_dates=["date"])
    ax.plot(demand_df["date"].dt.day_of_year, demand_df["energy_q95_kwh"], label=str(year), lw=0.8)
    print(
        f"{year}: Tage {len(demand_df)}, mittleres q95 {demand_df['energy_q95_kwh'].mean():.1f} kWh, "
        f"max q95 {demand_df['energy_q95_kwh'].max():.1f} kWh, "
        f"Temperatur {demand_df['temperature_c'].mean():.1f} C"
    )
ax.set(xlabel="Day of year", ylabel="q95 demand [kWh/day]", title="Daily demand per reference year")
ax.legend()
plt.tight_layout()
plt.show()


# %% H: VBZ-Fahrplan: aktive Fahrzeuge je Uhrzeit
# Zweck: Wie viele Fahrzeuge sind im Tagesverlauf gleichzeitig im Einsatz? (Orientierung für
# die Ladeplanung in der Optimierung.)
#
# DATENQUELLE: Verkehrsbetriebe Zürich (VBZ), "Fahrzeiten 2022 der VBZ im SOLL-IST-Vergleich
# (Nachführung eingestellt)", Open Data Zürich, Lizenz CC0,
# https://data.stadt-zuerich.ch/dataset/vbz_fahrzeiten_ogd_2022
# Wochendateien (Sonntag bis Samstag, je ca. 250 MB, eine Zeile je Haltestellenabschnitt):
# .../download/Fahrzeiten_SOLL_IST_<JJJJMMTT>_<JJJJMMTT>.csv
#
# ZEITSEMANTIK (am Datensatz geprüft): ist_ab_von bzw. ist_an_nach1 sind Sekunden nach
# Mitternacht des Datums datum_von bzw. datum_nach. betriebsdatum ist der Betriebstag
# (ca. 05:00 bis 01:30 des Folgetags). Alle Zeiten werden in Sekunden nach Mitternacht des
# Betriebstags umgerechnet, damit Fahrten nach Mitternacht am Ende des Betriebstags liegen.
import pathlib
import shutil
import textwrap
import urllib.request

VBZ_BASE_URL = "https://data.stadt-zuerich.ch/dataset/vbz_fahrzeiten_ogd_2022/download"
VBZ_CACHE_DIR = DATASET_DIR / "vbz"  # dataset/ ist gitignored
VBZ_FIGURE_DIR = DATASET_DIR / "figures"
VBZ_COLUMNS = [
    "linie",
    "betriebsdatum",
    "fahrzeug",
    "fahrt_id",
    "datum_von",
    "ist_ab_von",
    "datum_nach",
    "ist_an_nach1",
]
VBZ_DATE_FORMAT = "%d.%m.%y"
# Linien des ZTBus-Datensatzes (Widmer et al. 2023), siehe count_active_vehicles
ZTBUS_LINES = ("31", "32", "33", "46", "72", "83")

COLOR_TEXT = "#191919"
COLOR_SECONDARY = "#666666"
COLOR_CHROME = "#c2c2c2"
COLOR_GRID = "#e7e7e7"
COLOR_MEAN = "#257de0"


def load_vbz_week(week_start: str, week_end: str) -> pd.DataFrame:
    """Lädt eine VBZ-Wochendatei (SOLL-IST-Fahrzeiten) und liefert die benötigten Spalten.

    ``week_start`` und ``week_end`` im Format ``JJJJMMTT`` (Sonntag bis Samstag), z. B.
    ``"20220116"``, ``"20220122"``. Fehlt die Datei im Cache ``dataset/vbz/``, wird sie
    heruntergeladen (gestreamt, ca. 250 MB); danach wird nur aus dem Cache gelesen.
    """
    file_name = f"Fahrzeiten_SOLL_IST_{week_start}_{week_end}.csv"
    cache_path = VBZ_CACHE_DIR / file_name
    if not cache_path.exists():
        VBZ_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        partial_path = cache_path.with_name(file_name + ".part")
        request = urllib.request.Request(
            f"{VBZ_BASE_URL}/{file_name}", headers={"User-Agent": "seminar-data-script"}
        )
        print(f"Lade {file_name} herunter ...")
        with urllib.request.urlopen(request) as response, open(partial_path, "wb") as target:
            shutil.copyfileobj(response, target)
        partial_path.replace(cache_path)  # erst nach vollständigem Download sichtbar
    return pd.read_csv(
        cache_path, usecols=VBZ_COLUMNS, dtype={"linie": str, "fahrzeug": str}, encoding="utf-8-sig"
    )


def count_active_vehicles(
    timetable: pd.DataFrame,
    lines: tuple[str, ...] = ZTBUS_LINES,
    weekdays_only: bool = True,
    pause_threshold_minutes: float = 30,
    step_minutes: float = 15,
) -> pd.DataFrame:
    """Zählt die Fahrzeuge im Einsatz je Uhrzeit des Betriebstags.

    Methode (zur Zitation):
    1. Filter auf die Linien ``lines`` (Standard: Linien des ZTBus-Datensatzes, Widmer et al.
       2023). Gefiltert wird nach Linie, NICHT nach Fahrzeugtyp; die Linien können auch von
       anderen Fahrzeugen als Elektro-/Trolleybussen bedient werden. Optional nur Werktage
       (Montag bis Freitag des Betriebstags).
    2. Zeiten werden in Sekunden nach Mitternacht des Betriebstags umgerechnet:
       (datum - betriebsdatum) in Sekunden + ist_ab_von bzw. ist_an_nach1.
    3. Eine Fahrt (fahrt_id) je Fahrzeug und Betriebstag besteht aus vielen
       Haltestellenabschnitten; ihr Beginn ist die früheste Abfahrt, ihr Ende die späteste
       Ankunft (Ist-Zeiten).
    4. Je Fahrzeug und Betriebstag werden die Fahrten nach Beginn sortiert und zu
       Einsatzblöcken verbunden: Liegt der Beginn einer Fahrt weniger als
       ``pause_threshold_minutes`` nach dem bisherigen Blockende, gehört sie zum selben Block
       (Wendezeit); sonst beginnt ein neuer Block (Pause >= Schwelle = Einsatzende).
    5. Ein Fahrzeug zählt zur Uhrzeit x als aktiv, wenn x innerhalb eines seiner Blöcke liegt
       (Beginn <= x <= Ende). Ausgewertet wird auf einem Raster von ``step_minutes``.

    Rückgabe: DataFrame mit Index "hour" (Stunden nach Mitternacht des Betriebstags, 4.0 bis
    26.0, d. h. bis 02:00 des Folgetags), je Betriebstag eine Spalte und die Spalte "mean"
    (Mittel über die Betriebstage). ``attrs`` enthält "lines", "pause_threshold_minutes" und
    "vehicles_per_day" (verschiedene Fahrzeuge je Betriebstag).
    """
    data = timetable[timetable["linie"].isin(lines)].dropna(subset=["ist_ab_von", "ist_an_nach1"])
    operating_date = pd.to_datetime(data["betriebsdatum"], format=VBZ_DATE_FORMAT)
    if weekdays_only:
        keep = operating_date.dt.dayofweek < 5
        data, operating_date = data[keep], operating_date[keep]

    departure_date = pd.to_datetime(data["datum_von"], format=VBZ_DATE_FORMAT)
    arrival_date = pd.to_datetime(data["datum_nach"], format=VBZ_DATE_FORMAT)
    segments = pd.DataFrame(
        {
            "operating_date": operating_date,
            "vehicle": data["fahrzeug"],
            "trip": data["fahrt_id"],
            "start": (departure_date - operating_date).dt.total_seconds() + data["ist_ab_von"],
            "end": (arrival_date - operating_date).dt.total_seconds() + data["ist_an_nach1"],
        }
    )

    # Schritt 3: ein Datensatz je Fahrt
    trips = (
        segments.groupby(["operating_date", "vehicle", "trip"], as_index=False)
        .agg(start=("start", "min"), end=("end", "max"))
        .sort_values(["operating_date", "vehicle", "start"])
    )

    # Schritt 4: Einsatzblöcke; Vergleich mit dem bisher spätesten Ende des Fahrzeugs am Tag
    vehicle_day = trips.groupby(["operating_date", "vehicle"])
    previous_end = vehicle_day["end"].cummax().groupby([trips["operating_date"], trips["vehicle"]]).shift()
    gap_seconds = trips["start"] - previous_end
    starts_new_block = gap_seconds.isna() | (gap_seconds >= pause_threshold_minutes * 60)
    trips["block"] = starts_new_block.cumsum()
    blocks = trips.groupby("block").agg(
        operating_date=("operating_date", "first"), start=("start", "min"), end=("end", "max")
    )

    # Schritt 5: Zählung auf dem Zeitraster
    hours = np.arange(4, 26 + step_minutes / 120, step_minutes / 60)
    grid_seconds = hours * 3600
    active = {}
    for date, day_blocks in blocks.groupby("operating_date"):
        is_inside = (day_blocks["start"].to_numpy()[None, :] <= grid_seconds[:, None]) & (
            grid_seconds[:, None] <= day_blocks["end"].to_numpy()[None, :]
        )
        active[date.strftime("%Y-%m-%d")] = is_inside.sum(axis=1)
    result = pd.DataFrame(active, index=pd.Index(hours, name="hour"))
    result["mean"] = result.mean(axis=1)
    result.attrs["lines"] = sorted(set(data["linie"]))
    result.attrs["pause_threshold_minutes"] = pause_threshold_minutes
    result.attrs["vehicles_per_day"] = segments.groupby("operating_date")["vehicle"].nunique().to_numpy()
    return result


def summarize_active_vehicles(active: pd.DataFrame) -> dict:
    """Kennwerte der Mittelkurve: Morgenspitze (05-10 Uhr), Mittag (09-15 Uhr), Abendspitze (15-21 Uhr)."""
    mean = active["mean"]

    def peak(start_hour: float, end_hour: float) -> tuple[float, float]:
        window = mean[(mean.index >= start_hour) & (mean.index <= end_hour)]
        return float(window.idxmax()), float(window.max())

    midday = mean[(mean.index >= 9) & (mean.index <= 15)]
    return {
        "morning_peak": peak(5, 10),
        "midday_mean": float(midday.mean()),
        "evening_peak": peak(15, 21),
    }


def format_clock(hour: float) -> str:
    """Uhrzeit als "HH:MM"; Werte über 24 Stunden als Uhrzeit des Folgetags."""
    total_minutes = int(round(hour * 60))
    return f"{total_minutes // 60 % 24:02d}:{total_minutes % 60:02d}"


def plot_active_vehicles(
    active: pd.DataFrame, title: str | None = None, save_path: pathlib.Path | None = None
) -> plt.Figure:
    """Liniendiagramm der aktiven Fahrzeuge je Uhrzeit (statische Druckgrafik, helles Layout).

    Jeder Betriebstag als dünne graue Linie, das Mittel hervorgehoben; Beschriftung direkt an
    den Linien, drei Werte beschriftet (Morgenspitze, Mittag, Abendspitze). ``save_path`` ist
    der Dateipfad ohne Endung; gespeichert werden PNG und PDF.
    """
    day_columns = [column for column in active.columns if column != "mean"]
    summary = summarize_active_vehicles(active)
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)

    for column in day_columns:
        ax.plot(active.index, active[column], color=COLOR_CHROME, linewidth=0.8, zorder=1)
    ax.plot(active.index, active["mean"], color=COLOR_MEAN, linewidth=2, zorder=3)

    # Direktbeschriftung statt Legende
    ax.annotate(
        "Mittel Werktage", (active.index[-1], active["mean"].iloc[-1]), xytext=(0, 8),
        textcoords="offset points", ha="right", va="bottom", fontsize=8, color=COLOR_TEXT,
    )
    labelled_day = active[day_columns].iloc[:, 0]
    label_hour = 21.75
    ax.annotate(
        "einzelne Werktage", (label_hour, labelled_day.loc[label_hour]), xytext=(0, 8),
        textcoords="offset points", ha="left", va="bottom", fontsize=8, color=COLOR_SECONDARY,
    )

    # Höchstens drei Werte beschriften
    arrow = {"arrowstyle": "-", "color": COLOR_SECONDARY, "linewidth": 0.6, "shrinkA": 0, "shrinkB": 2}
    for hour, value in (summary["morning_peak"], summary["evening_peak"]):
        ax.annotate(
            f"Spitze {value:.0f}", (hour, value), xytext=(0, 22), textcoords="offset points",
            ha="center", va="bottom", fontsize=8, color=COLOR_TEXT, arrowprops=arrow,
        )
    midday_value = summary["midday_mean"]
    ax.plot([9, 15], [midday_value, midday_value], color=COLOR_SECONDARY, linewidth=0.8, linestyle=(0, (3, 2)), zorder=4)
    ax.annotate(
        f"Mittag (09–15 Uhr) Ø {midday_value:.0f}", (12, midday_value), xytext=(0, -14),
        textcoords="offset points", ha="center", va="top", fontsize=8, color=COLOR_TEXT,
    )

    # Achsen und zurückhaltende Gestaltung
    ticks = np.arange(4, 27, 2)
    ax.set_xticks(ticks, [format_clock(tick) for tick in ticks])
    ax.set_xlim(4, 26)
    ax.set_ylim(0, active[day_columns].to_numpy().max() * 1.25)
    ax.set_xlabel("Uhrzeit (Betriebstag)", color=COLOR_SECONDARY)
    ax.set_ylabel("Fahrzeuge im Einsatz", color=COLOR_SECONDARY)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=COLOR_GRID, linewidth=0.6)
    ax.grid(axis="x", visible=False)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(COLOR_CHROME)
    ax.tick_params(colors=COLOR_CHROME, labelcolor=COLOR_SECONDARY)
    if title:
        ax.set_title(title, color=COLOR_TEXT, loc="left", fontsize=11)

    # Fußnote: Datum und Linien aus den Daten
    dates = pd.to_datetime(day_columns)
    if dates.min().to_period("M") == dates.max().to_period("M"):
        date_text = f"{dates.min():%d}.–{dates.max():%d.%m.%Y}"
    else:
        date_text = f"{dates.min():%d.%m.}–{dates.max():%d.%m.%Y}"
    caption = (
        "Quelle: VBZ, Fahrzeiten SOLL-IST 2022 (Open Data Zürich, CC0); "
        f"Linien {', '.join(active.attrs['lines'])}; Werktage {date_text}; eigene Auswertung "
        f"(Pause ≥ {active.attrs['pause_threshold_minutes']:.0f} min = Einsatzende)"
    )
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.text(0.01, 0.01, textwrap.fill(caption, 120), fontsize=6.5, color=COLOR_SECONDARY, va="bottom")

    if save_path is not None:
        save_path.parent.mkdir(parents=True, exist_ok=True)
        for suffix in (".png", ".pdf"):
            fig.savefig(save_path.with_suffix(suffix), dpi=150)
    plt.show()
    return fig


vbz_timetable = load_vbz_week("20220116", "20220122")
active_vehicles = count_active_vehicles(vbz_timetable)
vbz_summary = summarize_active_vehicles(active_vehicles)

print("\nFahrzeuge je Werktag (verschiedene Fahrzeuge):", active_vehicles.attrs["vehicles_per_day"])
print("Aktive Fahrzeuge je volle Stunde (Mittel über Werktage):")
print(active_vehicles.loc[np.arange(4, 27), "mean"].rename(index=format_clock).round(1).to_string())
print(
    f"Morgenspitze {vbz_summary['morning_peak'][1]:.1f} um {format_clock(vbz_summary['morning_peak'][0])}, "
    f"Abendspitze {vbz_summary['evening_peak'][1]:.1f} um {format_clock(vbz_summary['evening_peak'][0])}, "
    f"Mittel 09-15 Uhr {vbz_summary['midday_mean']:.1f}"
)

plot_active_vehicles(
    active_vehicles,
    title="Trolleybusse im Einsatz je Uhrzeit (VBZ, Werktage)",
    save_path=VBZ_FIGURE_DIR / "vbz_active_vehicles",
)
