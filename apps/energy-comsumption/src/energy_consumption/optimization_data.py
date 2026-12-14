"""Hilfsfunktionen für die Bedarfsaufbereitung (scripts/prepare_optimization_data.py).

Bewusst getrennt von ``metadata.py`` gehalten; dieses Modul importiert nur daraus.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd
from ngboost import NGBRegressor
from ngboost.distns import Gamma

from energy_consumption.metadata import (
    PATH_TO_METADATA,
    ROAD_TIME_COLUMN_NAME,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
    load_and_prepare_metadata,
)

# Nur von scripts/train_ngboost_model_optimization.py verwendet (dokumentierter Vergleich:
# die Geschwindigkeitsvariante war schlechter, das Bedarfsprofil nutzt TRAINING_COLUMNS).
SPEED_COLUMN_NAME = "speed_kmh"
# Strecke und Fahrzeit sind nahezu kollinear (r = 0.993), daher wird die Fahrzeit
# durch die mittlere Geschwindigkeit ersetzt (die Strecke bleibt erhalten).
OPTIMIZATION_TRAINING_COLUMNS = [
    column for column in TRAINING_COLUMNS if column != ROAD_TIME_COLUMN_NAME
] + [SPEED_COLUMN_NAME]


def add_speed_feature(df: pd.DataFrame) -> pd.DataFrame:
    """Gibt eine Kopie eines aufbereiteten DataFrames mit ``speed_kmh`` zurück.

    speed_kmh = drivenDistance [m] / 1000 / (roadTime [s] / 3600). Die Eingabe
    (und metadata.py) bleibt unverändert.
    """
    result = df.copy()
    result[SPEED_COLUMN_NAME] = (
        result["drivenDistance"] / 1000 / (result[ROAD_TIME_COLUMN_NAME] / 3600)
    )
    return result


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


def build_ngboost(
    dist=Gamma,
    n_estimators: int = 500,
    learning_rate: float = 0.03,
    random_state: int = 42,
) -> NGBRegressor:
    """Nicht trainierter NGBoost-Regressor (Einstellungen wie scripts/train_ngboost_model.py)."""
    return NGBRegressor(
        Dist=dist,
        n_estimators=n_estimators,
        learning_rate=learning_rate,
        verbose=False,
        random_state=random_state,
    )


def train_mission_model(
    features: pd.DataFrame, targets: pd.Series, dist=Gamma
) -> NGBRegressor:
    """Trainiert das Energiemodell je Fahrt (Merkmale: TRAINING_COLUMNS, Ziel in kWh)."""
    model = build_ngboost(dist=dist)
    model.fit(features, targets)
    return model


PREDICT_CHUNK_SIZE = 100_000  # Zeilen je pred_dist-Aufruf


@dataclass(frozen=True)
class BootstrapResult:
    """Ergebnis von ``bootstrap_daily_energy``.

    daily_samples: Tagesenergie [kWh], Form (Tage, number_of_draws).
    drawn_bus_days: gezogene Busstag-Indizes, Form (Tage, number_of_draws).
    model_temperature_c: mittlere Modelltemperatur je Tag [Grad C] (Mittel über alle Fahrten).
    fallback_dates: Zahl der Daten, deren Kandidatenpool kleiner als ``min_pool`` war.
    """

    daily_samples: np.ndarray
    drawn_bus_days: np.ndarray
    model_temperature_c: np.ndarray
    fallback_dates: int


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
    min_pool: int = 10,
) -> BootstrapResult:
    """Bootstrap der Tagesenergie je Datum (Busstage ziehen, Fahrten vorhersagen, summieren).

    Je Datum werden ``number_of_draws`` historische Busstage gezogen (Kandidatenpool: gleicher
    Wochentag, falls ``condition_on_weekday``; Monat innerhalb +/- ``month_window``, zirkulär,
    falls nicht None). Hat der Pool weniger als ``min_pool`` Busstage, wird nur nach Wochentag
    (bzw. ohne Bedingung) gefiltert. Jede gezogene Fahrt wird mit der Tagesmitteltemperatur des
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
    fallbacks = 0
    for i, date in enumerate(dates):
        if condition_on_weekday:
            base_mask = bus_day_weekday == date.weekday()
        else:
            base_mask = np.ones(len(bus_day_weekday), dtype=bool)
        if month_window is None:
            pool = np.flatnonzero(base_mask)
        else:
            pool = np.flatnonzero(
                base_mask & (circular_month_distance(bus_day_month, date.month) <= month_window)
            )
            if len(pool) < min_pool:
                pool = np.flatnonzero(base_mask)
                fallbacks += 1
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
    mission_model_c = weather_c[date_index]
    mission_features["temperature_ambient_mean"] = mission_model_c + 273.15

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
    model_temperature_c = np.bincount(
        date_index, weights=mission_model_c, minlength=len(dates)
    ) / np.bincount(date_index, minlength=len(dates))
    return BootstrapResult(daily_samples, drawn, model_temperature_c, fallbacks)
