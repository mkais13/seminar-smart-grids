"""Metadata loading and reproducible train/CV/holdout splitting."""

from __future__ import annotations

from enum import StrEnum
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import KFold, TimeSeriesSplit, train_test_split

PATH_TO_METADATA = Path(__file__) / "../../../../../dataset/metaData.csv"
TARGET_COLUMN_NAME = "energyConsumption"
DATE_COLUMN_NAME = "startTime_iso"
TIME_COLUMNS = ["startTime_iso", "endTime_iso"]
RELEVANT_COLUMNS = [
    "busNumber",
    "drivenDistance",
    "busRoute",
    "temperature_ambient_mean",
    "itcs_numberOfPassengers_mean",
    "status_gridIsAvailable_mean",
]
ROAD_TIME_COLUMN_NAME = "roadTime"
MONTH_COLUMN_NAME = "month"
WEEKDAY_COLUMN_NAME = "weekday"
TRAINING_COLUMNS = RELEVANT_COLUMNS + [
    ROAD_TIME_COLUMN_NAME,
    MONTH_COLUMN_NAME,
    WEEKDAY_COLUMN_NAME,
]
DEFAULT_TEST_SIZE = 0.2
DEFAULT_CV_FOLDS = 5
DEFAULT_RANDOM_STATE = 42


class SplitStrategy(StrEnum):
    RANDOM = "random"
    TEMPORAL = "temporal"


def load_and_prepare_metadata(
    path_to_metadata: Path,
    *,
    include_start_time: bool = False,
) -> pd.DataFrame:
    """Load trip metadata, engineer model features, and convert energy to kWh."""
    metadata_df = pd.read_csv(path_to_metadata.resolve())
    prepared = metadata_df[
        [TARGET_COLUMN_NAME, *TIME_COLUMNS, *RELEVANT_COLUMNS]
    ].copy()
    start_time = pd.to_datetime(metadata_df["startTime_iso"])
    end_time = pd.to_datetime(metadata_df["endTime_iso"])
    prepared[ROAD_TIME_COLUMN_NAME] = (end_time - start_time).dt.total_seconds()
    prepared[MONTH_COLUMN_NAME] = start_time.dt.month
    prepared[WEEKDAY_COLUMN_NAME] = start_time.dt.day_of_week

    columns_to_drop = ["endTime_iso"]
    if not include_start_time:
        columns_to_drop.append("startTime_iso")
    prepared = prepared.drop(columns_to_drop, axis=1)
    prepared["busNumber"] = pd.Categorical(prepared["busNumber"]).codes
    prepared["busRoute"] = pd.Categorical(prepared["busRoute"]).codes
    prepared[TARGET_COLUMN_NAME] = prepared[TARGET_COLUMN_NAME] / 3_600_000
    return prepared


def make_data_splits(
    dates: pd.Series,
    *,
    test_size: float = DEFAULT_TEST_SIZE,
    cv_folds: int = DEFAULT_CV_FOLDS,
    random_state: int = DEFAULT_RANDOM_STATE,
    split_strategy: SplitStrategy = SplitStrategy.TEMPORAL,
) -> tuple[np.ndarray, np.ndarray, list[tuple[np.ndarray, np.ndarray]]]:
    """Return holdout indices and CV folds indexed relative to training data."""
    if not 0 < test_size < 1:
        raise ValueError("test_size must be between 0 and 1")
    if cv_folds < 2:
        raise ValueError("cv_folds must be at least 2")
    split_strategy = SplitStrategy(split_strategy)

    sample_count = len(dates)
    sample_indices = np.arange(sample_count)
    normalized_dates = pd.to_datetime(dates, utc=True).dt.normalize()

    if split_strategy is SplitStrategy.RANDOM:
        train_indices, test_indices = train_test_split(
            sample_indices,
            test_size=test_size,
            random_state=random_state,
            shuffle=True,
        )
        cv = KFold(n_splits=cv_folds, shuffle=True, random_state=random_state)
        cv_splits = list(cv.split(train_indices))
    elif split_strategy is SplitStrategy.TEMPORAL:
        unique_dates = pd.Index(normalized_dates.unique()).sort_values()
        if len(unique_dates) <= cv_folds:
            raise ValueError(
                "Not enough distinct trip dates for the requested CV folds"
            )

        rows_per_date = normalized_dates.value_counts().reindex(unique_dates).to_numpy()
        cumulative_rows = np.cumsum(rows_per_date)
        possible_cutoffs = cumulative_rows[:-1]
        target_train_count = sample_count * (1 - test_size)
        cutoff_date_index = int(
            np.argmin(np.abs(possible_cutoffs - target_train_count))
        )
        train_date_count = cutoff_date_index + 1
        train_dates = unique_dates[:train_date_count]
        train_mask = normalized_dates.isin(train_dates).to_numpy()
        train_indices = sample_indices[train_mask]
        test_indices = sample_indices[~train_mask]

        training_date_ids = pd.Index(train_dates).get_indexer(
            normalized_dates.iloc[train_indices]
        )
        cv = TimeSeriesSplit(n_splits=cv_folds)
        cv_splits = []
        for fold_train_dates, fold_validation_dates in cv.split(train_dates):
            fold_train = np.flatnonzero(np.isin(training_date_ids, fold_train_dates))
            fold_validation = np.flatnonzero(
                np.isin(training_date_ids, fold_validation_dates)
            )
            cv_splits.append((fold_train, fold_validation))
    else:
        raise ValueError("split_strategy must be 'temporal' or 'random'")

    if len(train_indices) < cv_folds + 1 or len(test_indices) == 0:
        raise ValueError(
            "The selected split does not leave enough samples for training and CV"
        )
    return train_indices, test_indices, cv_splits
