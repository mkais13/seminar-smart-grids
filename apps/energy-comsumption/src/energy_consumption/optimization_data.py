import json
import urllib.request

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
    "&models=era5"
)


def load_missions_with_dates() -> pd.DataFrame:
    metadata_df = pd.read_csv(PATH_TO_METADATA.resolve())
    start = pd.to_datetime(metadata_df["startTime_iso"]).dt.tz_localize(None)
    end = pd.to_datetime(metadata_df["endTime_iso"]).dt.tz_localize(None)
    return pd.DataFrame(
        {
            "date": start.dt.normalize(),
            "weekday": start.dt.weekday,
            "month": start.dt.month,
            "busNumber": metadata_df["busNumber"],
            "drivenDistance": metadata_df["drivenDistance"],
            "roadTime": (end - start).dt.total_seconds(),
        }
    )


def load_model_data_with_dates() -> tuple[pd.DataFrame, pd.DataFrame]:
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


MAX_OPERATING_HOURS = 24.0


def add_bus_days(missions_df: pd.DataFrame) -> pd.DataFrame:
    missions_df["bus_day"] = missions_df.groupby(["busNumber", "date"]).ngroup()
    return missions_df.groupby("bus_day").agg(
        weekday=("weekday", "first"),
        month=("month", "first"),
        n_missions=("bus_day", "size"),
        operating_hours=("roadTime", lambda seconds: seconds.sum() / 3600),
    )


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
    return fit_selected_model(
        "ngboost",
        MODEL_COVERAGE_PROBABILITY,
        MODEL_RANDOM_STATE,
        SELECTED_NGBOOST_PARAMETERS,
        features,
        targets,
    )


PREDICT_CHUNK_SIZE = 100_000


def circular_month_distance(month_a, month_b):
    difference = np.abs(month_a - month_b)
    return np.minimum(difference, 12 - difference)


def matching_bus_days(
    bus_days_df: pd.DataFrame, date: pd.Timestamp, month_window: int
) -> np.ndarray:
    return np.flatnonzero(
        (bus_days_df["operating_hours"].to_numpy() <= MAX_OPERATING_HOURS)
        & (bus_days_df["weekday"].to_numpy() == date.weekday())
        & (
            circular_month_distance(bus_days_df["month"].to_numpy(), date.month)
            <= month_window
        )
    )


def build_mission_features(
    feature_values: np.ndarray,
    bus_days_df: pd.DataFrame,
    dates: pd.DatetimeIndex,
    daily_temperature_c: np.ndarray,
    bus_day: np.ndarray,
    date_index: np.ndarray,
) -> tuple[pd.DataFrame, np.ndarray]:
    counts = bus_days_df["n_missions"].to_numpy()
    mission_starts = np.cumsum(counts) - counts
    missions = counts[bus_day]
    row_id = np.repeat(np.arange(len(bus_day)), missions)
    within = np.arange(missions.sum()) - np.repeat(np.cumsum(missions) - missions, missions)
    rows = mission_starts[bus_day][row_id] + within
    features = pd.DataFrame(feature_values[rows], columns=TRAINING_COLUMNS)
    mission_date = date_index[row_id]
    features["temperature_ambient_mean"] = (
        np.asarray(daily_temperature_c, dtype=float)[mission_date] + 273.15
    )
    features["month"] = dates.month.to_numpy()[mission_date]
    features["weekday"] = dates.day_of_week.to_numpy()[mission_date]
    return features, row_id


def bootstrap_daily_energy(
    model: NGBRegressor,
    feature_values: np.ndarray,
    bus_days_df: pd.DataFrame,
    dates: pd.DatetimeIndex,
    daily_temperature_c: np.ndarray,
    rng: np.random.Generator,
    number_of_draws: int,
    month_window: int = 1,
) -> np.ndarray:
    drawn = np.concatenate(
        [
            rng.choice(
                matching_bus_days(bus_days_df, date, month_window),
                size=number_of_draws,
                replace=True,
            )
            for date in dates
        ]
    )
    date_index = np.repeat(np.arange(len(dates)), number_of_draws)
    features, row_id = build_mission_features(
        feature_values, bus_days_df, dates, daily_temperature_c, drawn, date_index
    )
    samples = np.empty(len(features))
    for start in range(0, len(features), PREDICT_CHUNK_SIZE):
        chunk = features.iloc[start : start + PREDICT_CHUNK_SIZE]
        samples[start : start + PREDICT_CHUNK_SIZE] = model.pred_dist(chunk).dist.rvs(
            random_state=rng
        )
    return np.bincount(row_id, weights=samples, minlength=len(drawn)).reshape(
        len(dates), number_of_draws
    )


def candidate_daily_energy(
    model: NGBRegressor,
    feature_values: np.ndarray,
    bus_days_df: pd.DataFrame,
    dates: pd.DatetimeIndex,
    daily_temperature_c: np.ndarray,
    quantiles: dict[str, float],
    month_window: int = 1,
) -> pd.DataFrame:
    pools = [matching_bus_days(bus_days_df, date, month_window) for date in dates]
    bus_day = np.concatenate(pools)
    date_index = np.repeat(np.arange(len(dates)), [len(pool) for pool in pools])
    features, row_id = build_mission_features(
        feature_values, bus_days_df, dates, daily_temperature_c, bus_day, date_index
    )
    distribution = model.pred_dist(features).dist

    result = pd.DataFrame(
        {"date": dates.strftime("%Y-%m-%d").to_numpy()[date_index], "bus_day": bus_day}
    )
    for name, level in quantiles.items():
        result[name] = np.bincount(
            row_id, weights=distribution.ppf(level), minlength=len(bus_day)
        )
    return result
