"""Hilfsfunktionen für die Bedarfsaufbereitung (scripts/prepare_optimization_data.py).

Bewusst getrennt von ``datasets.py`` und ``training.py`` gehalten; dieses Modul importiert nur daraus.
"""

import json
import urllib.request
from dataclasses import dataclass

import numpy as np
import pandas as pd
from ngboost import NGBRegressor
from ngboost.distns import LogNormal
from ngboost.scores import CRPScore
from sklearn.tree import DecisionTreeRegressor

from energy_consumption.datasets import (
    DEFAULT_RANDOM_STATE,
    PATH_TO_METADATA,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
    load_and_prepare_metadata,
)
from energy_consumption.training import fit_selected_model

DATASET_DIR = PATH_TO_METADATA.resolve().parent
WEATHER_PATH = DATASET_DIR / "weather_zurich_daily.csv"
# Zürich, Open-Meteo-Archiv, Modell ERA5 (Reanalyse, keine Stationsmessung)
WEATHER_LATITUDE = 47.3769
WEATHER_LONGITUDE = 8.5417
WEATHER_START_YEAR = 1991
WEATHER_END_YEAR = 2025
WEATHER_URL = (
    "https://archive-api.open-meteo.com/v1/archive"
    f"?latitude={WEATHER_LATITUDE}&longitude={WEATHER_LONGITUDE}"
    f"&start_date={WEATHER_START_YEAR}-01-01&end_date={WEATHER_END_YEAR}-12-31"
    "&daily=temperature_2m_mean,temperature_2m_min,temperature_2m_max"
    "&timezone=Europe%2FZurich"
    "&models=era5"  # reines ERA5, sonst mischt "best_match" ERA5, ERA5-Land und ECMWF IFS
)


def load_missions_with_dates() -> pd.DataFrame:
    """Lädt die Fahrten mit Kalenderinformationen (ursprüngliche busNumber bleibt erhalten).

    Zeitstempel werden als UTC gelesen; ``startTime`` und ``date`` sind naive UTC-Werte,
    ``date`` ist der Starttag auf Mitternacht normalisiert.

    Spalten: startTime (datetime), date (datetime), weekday (0=Mo), month,
    busNumber, drivenDistance [m], roadTime [s], temperature_ambient_mean [K],
    energyConsumption [kWh].

    Eine Zeile je Zeile in metaData.csv (keine Filterung, keine kategoriale Kodierung).
    """
    metadata_df = pd.read_csv(PATH_TO_METADATA.resolve())
    # Zeitstempel sind UTC ("Z"); Zeitzone entfernen, um naive Datetimes zu erhalten
    start = pd.to_datetime(metadata_df["startTime_iso"]).dt.tz_localize(None)
    end = pd.to_datetime(metadata_df["endTime_iso"]).dt.tz_localize(None)
    return pd.DataFrame(
        {
            "startTime": start,
            "date": start.dt.normalize(),
            "weekday": start.dt.weekday,
            "month": start.dt.month,
            "busNumber": metadata_df["busNumber"],
            "drivenDistance": metadata_df["drivenDistance"],
            "roadTime": (end - start).dt.total_seconds(),
            "temperature_ambient_mean": metadata_df["temperature_ambient_mean"],
            "energyConsumption": metadata_df[TARGET_COLUMN_NAME] / 3_600_000,
        }
    )


def load_model_data_with_dates() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Gibt (aufbereitete Modelldaten, Fahrt-Kalenderdaten) zurück, zeilenweise ausgerichtet.

    Der erste DataFrame ist exakt ``load_and_prepare_metadata`` (Kategoriecodes für
    busNumber/busRoute, kWh-Ziel). Der zweite ist ``load_missions_with_dates``
    (ursprüngliche busNumber, date, weekday, month). Beide werden aus denselben CSV-Zeilen
    in derselben Reihenfolge erzeugt und haben denselben Index.
    """
    prepared_df = load_and_prepare_metadata(PATH_TO_METADATA.resolve())
    missions_df = load_missions_with_dates()
    assert len(prepared_df) == len(missions_df)
    assert (prepared_df.index == missions_df.index).all()
    assert np.allclose(
        prepared_df["drivenDistance"].to_numpy(),
        missions_df["drivenDistance"].to_numpy(),
        equal_nan=True,
    )
    return prepared_df, missions_df


def load_zurich_daily_weather() -> pd.DataFrame:
    """Tägliche Zürcher Temperatur (1991-2025), Index ``date``.

    Spalten: temperature_2m_mean, temperature_2m_min, temperature_2m_max in Grad C.
    Fehlt die Cache-Datei ``dataset/weather_zurich_daily.csv``, wird sie von Open-Meteo
    heruntergeladen und gespeichert.
    """
    if not WEATHER_PATH.exists():
        request = urllib.request.Request(
            WEATHER_URL, headers={"User-Agent": "seminar-smart-grids-script"}
        )
        with urllib.request.urlopen(request, timeout=120) as response:
            payload = json.load(response)
        pd.DataFrame(payload["daily"]).rename(columns={"time": "date"}).to_csv(
            WEATHER_PATH, index=False
        )
        print("Downloaded and cached:", WEATHER_PATH)
    return pd.read_csv(WEATHER_PATH, parse_dates=["date"]).set_index("date")


# Busstage mit mehr Fahrzeit sind keine realen Betriebstage, sondern entstehen durch die
# Zuordnung der Fahrten über das Startdatum (betrifft nur Bus 183, 26.05.2022: 38.5 h, 886 kWh).
MAX_OPERATING_HOURS = 24.0


def add_bus_days(missions_df: pd.DataFrame) -> pd.DataFrame:
    """Fasst die Fahrten zu Busstagen zusammen (ein Busstag = ein Bus an einem Datum).

    Fügt ``missions_df`` die Spalte ``bus_day`` (laufende Nummer des Busstags) hinzu und
    gibt eine Tabelle mit einer Zeile je Busstag zurück: busNumber, date, weekday, month,
    n_missions (Fahrten), energy_kwh und operating_hours (Summen der Fahrten). Die
    Busstag-Nummern sind aufsteigend sortiert, die Zeilen der Tabelle liegen in dieser Reihenfolge.
    """
    missions_df["bus_day"] = missions_df.groupby(["busNumber", "date"]).ngroup()
    return missions_df.groupby("bus_day").agg(
        busNumber=("busNumber", "first"),
        date=("date", "first"),
        weekday=("weekday", "first"),
        month=("month", "first"),
        n_missions=("bus_day", "size"),
        energy_kwh=("energyConsumption", "sum"),
        operating_hours=("roadTime", lambda seconds: seconds.sum() / 3600),
    )


# NGBoost-Modell aus Kapitel 4 (Modellvergleich in comparison.py, Lauf
# run-coverage-0.950-1ce77f046299): Auswahl per zeitlich vorwärts gerichteter Kreuzvalidierung
# auf dem Trainingsanteil (Pinball-Loss bei alpha = 0.95). Für die Bedarfsprofile wird dasselbe
# Modell mit diesen Parametern auf allen Fahrten neu trainiert.
SELECTED_NGBOOST_PARAMETERS = {
    "Dist": LogNormal,
    "Score": CRPScore,
    "Base": DecisionTreeRegressor(max_depth=3, min_samples_leaf=20),
    "n_estimators": 200,
    "learning_rate": 0.03,
    "minibatch_frac": 1.0,
    "col_sample": 0.7,
    "early_stopping_rounds": 10,
}
MODEL_COVERAGE_PROBABILITY = 0.95
MODEL_RANDOM_STATE = DEFAULT_RANDOM_STATE


def train_mission_model(features: pd.DataFrame, targets: pd.Series) -> NGBRegressor:
    """Trainiert das Energiemodell je Fahrt aus Kapitel 4 (Merkmale TRAINING_COLUMNS, kWh)."""
    return fit_selected_model(
        "ngboost",
        MODEL_COVERAGE_PROBABILITY,
        MODEL_RANDOM_STATE,
        SELECTED_NGBOOST_PARAMETERS,
        features,
        targets,
    )


PREDICT_CHUNK_SIZE = 100_000  # Zeilen je pred_dist-Aufruf


@dataclass(frozen=True)
class BootstrapResult:
    """Ergebnis von ``bootstrap_daily_energy``.

    daily_samples: Tagesenergie [kWh], Form (Tage, number_of_draws).
    drawn_bus_days: gezogene Busstag-Indizes, Form (Tage, number_of_draws).
    """

    daily_samples: np.ndarray
    drawn_bus_days: np.ndarray


def circular_month_distance(month_a, month_b):
    """Zirkulärer Abstand zweier Monate (1..12), z. B. Dezember und Januar = 1."""
    difference = np.abs(month_a - month_b)
    return np.minimum(difference, 12 - difference)


def bootstrap_daily_energy(
    model: NGBRegressor,
    feature_values: np.ndarray,
    bus_day_mission_counts: np.ndarray,
    bus_day_weekday: np.ndarray,
    bus_day_month: np.ndarray,
    dates: pd.DatetimeIndex,
    daily_temperature_c: np.ndarray,
    rng: np.random.Generator,
    number_of_draws: int,
    condition_on_weekday: bool = True,
    month_window: int | None = 1,
    temperature_override_c: float | None = None,
    bus_day_in_pool: np.ndarray | None = None,
) -> BootstrapResult:
    """Bootstrap der Tagesenergie je Datum (Busstage ziehen, Fahrten vorhersagen, summieren).

    Je Datum werden ``number_of_draws`` historische Busstage gezogen (Kandidatenpool: gleicher
    Wochentag, falls ``condition_on_weekday``; Monat innerhalb +/- ``month_window``, zirkulär,
    falls nicht None). ``bus_day_in_pool`` (bool je Busstag) schließt Busstage vom Ziehen aus
    (None = alle erlaubt). Es gibt keine Ausweichregel: auch kleine Pools (min. 9 Busstage, Sonntage
    im Januar) werden direkt verwendet. Jede gezogene Fahrt wird mit der Tagesmitteltemperatur des
    Datums (oder der konstanten ``temperature_override_c``) vorhergesagt und je Fahrt ein
    Energiewert aus der Verteilung gezogen; die Summe je gezogenem Busstag ist ein Tagessample.

    ``feature_values`` sind die Modellmerkmale (Spalten TRAINING_COLUMNS) aller Fahrten, nach
    Busstag sortiert; ``bus_day_*`` sind je Busstag (gleiche Sortierung wie die Fahrten).
    Der Zufallszahlengenerator ``rng`` wird fortgeschrieben (Reihenfolge: erst alle Busstag-
    Ziehungen, dann die Energieziehungen in Blöcken).
    """
    weather_c = np.asarray(daily_temperature_c, dtype=float)
    if temperature_override_c is not None:
        weather_c = np.full(len(dates), float(temperature_override_c))
    assert np.isfinite(weather_c).all(), "missing temperature data"
    mission_starts = np.concatenate([[0], np.cumsum(bus_day_mission_counts)[:-1]])

    # Busstage je Datum ziehen
    drawn = np.empty((len(dates), number_of_draws), dtype=np.int64)
    for i, date in enumerate(dates):
        if condition_on_weekday:
            base_mask = bus_day_weekday == date.weekday()
        else:
            base_mask = np.ones(len(bus_day_weekday), dtype=bool)
        if bus_day_in_pool is not None:
            base_mask = base_mask & bus_day_in_pool
        if month_window is None:
            pool = np.flatnonzero(base_mask)
        else:
            pool = np.flatnonzero(
                base_mask & (circular_month_distance(bus_day_month, date.month) <= month_window)
            )
        drawn[i] = rng.choice(pool, size=number_of_draws, replace=True)

    # Auf Fahrten erweitern: eine Zeile je Fahrt jedes gezogenen Busstags
    flat_days = drawn.ravel()
    counts = bus_day_mission_counts[flat_days]
    draw_id = np.repeat(np.arange(len(flat_days)), counts)  # Index in drawn.ravel()
    within = np.arange(counts.sum()) - np.repeat(np.cumsum(counts) - counts, counts)
    rows = mission_starts[flat_days][draw_id] + within
    mission_features = pd.DataFrame(feature_values[rows], columns=TRAINING_COLUMNS)
    date_index = draw_id // number_of_draws
    # Tagesmitteltemperatur des Referenzdatums als Temperaturmerkmal jeder gezogenen Fahrt
    mission_features["temperature_ambient_mean"] = weather_c[date_index] + 273.15
    # Kalendermerkmale des Referenzdatums (Wochentag 0 = Mo, wie in datasets.py)
    mission_features["month"] = dates.month.to_numpy()[date_index]
    mission_features["weekday"] = dates.day_of_week.to_numpy()[date_index]

    # in Blöcken vorhersagen und je Fahrt eine Energieprobe ziehen
    samples = np.empty(len(mission_features))
    for start in range(0, len(mission_features), PREDICT_CHUNK_SIZE):
        chunk = mission_features.iloc[start : start + PREDICT_CHUNK_SIZE]
        samples[start : start + PREDICT_CHUNK_SIZE] = model.pred_dist(chunk).dist.rvs(
            random_state=rng
        )
    daily_samples = np.bincount(draw_id, weights=samples, minlength=len(flat_days)).reshape(
        len(dates), number_of_draws
    )
    return BootstrapResult(daily_samples, drawn)


def candidate_daily_energy(
    model: NGBRegressor,
    feature_values: np.ndarray,
    bus_days_df: pd.DataFrame,
    dates: pd.DatetimeIndex,
    daily_temperature_c: np.ndarray,
    quantiles: dict[str, float],
    month_window: int = 1,
) -> pd.DataFrame:
    """Tagesenergie aller passenden Busstage je Datum, je Fahrt mit festem Quantil.

    Passend sind Busstage mit gleichem Wochentag, Monat innerhalb +/- ``month_window``
    (zirkulär) und höchstens ``MAX_OPERATING_HOURS`` Fahrzeit. Jede Fahrt wird mit
    Temperatur, Monat und Wochentag des Datums vorhergesagt; das Quantil jeder Fahrt wird je
    Busstag summiert. Da das Quantil fest ist, hat jeder Busstag je Datum genau einen Wert.
    Zufallsjahre entstehen daraus durch Ziehen einer Zeile je Datum (general.random_years).

    ``quantiles`` ordnet Spaltennamen einem Niveau zu, z. B. ``{"energy_q95_kwh": 0.95}``.
    ``feature_values`` wie in ``bootstrap_daily_energy`` (Fahrten nach Busstag sortiert).
    Rückgabe: eine Zeile je Datum und Busstag (date, bus_day, Quantilspalten).
    """
    counts = bus_days_df["n_missions"].to_numpy()
    weekday = bus_days_df["weekday"].to_numpy()
    month = bus_days_df["month"].to_numpy()
    allowed = bus_days_df["operating_hours"].to_numpy() <= MAX_OPERATING_HOURS
    mission_starts = np.cumsum(counts) - counts

    pools = [
        np.flatnonzero(
            allowed
            & (weekday == date.weekday())
            & (circular_month_distance(month, date.month) <= month_window)
        )
        for date in dates
    ]
    bus_day = np.concatenate(pools)
    date_index = np.repeat(np.arange(len(dates)), [len(pool) for pool in pools])

    # eine Zeile je Fahrt jedes Kandidaten
    missions = counts[bus_day]
    candidate = np.repeat(np.arange(len(bus_day)), missions)
    within = np.arange(missions.sum()) - np.repeat(np.cumsum(missions) - missions, missions)
    rows = mission_starts[bus_day][candidate] + within
    features = pd.DataFrame(feature_values[rows], columns=TRAINING_COLUMNS)
    features["temperature_ambient_mean"] = (
        np.asarray(daily_temperature_c, dtype=float)[date_index][candidate] + 273.15
    )
    features["month"] = dates.month.to_numpy()[date_index][candidate]
    features["weekday"] = dates.day_of_week.to_numpy()[date_index][candidate]
    distribution = model.pred_dist(features).dist

    result = pd.DataFrame(
        {"date": dates.strftime("%Y-%m-%d").to_numpy()[date_index], "bus_day": bus_day}
    )
    for name, level in quantiles.items():
        result[name] = np.bincount(
            candidate, weights=distribution.ppf(level), minlength=len(bus_day)
        )
    return result
