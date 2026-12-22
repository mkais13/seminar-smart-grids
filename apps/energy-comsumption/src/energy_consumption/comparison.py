"""Orchestrate the model comparison and its cached experiment artifacts."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from joblib import Memory

from energy_consumption.datasets import (
    DEFAULT_CV_FOLDS,
    DEFAULT_RANDOM_STATE,
    DEFAULT_TEST_SIZE,
    PATH_TO_METADATA,
    TARGET_COLUMN_NAME,
    TRAINING_COLUMNS,
    SplitStrategy,
    load_and_prepare_metadata,
    make_data_splits,
)
from energy_consumption.evaluation import (
    BOOTSTRAP_REPLICATES,
    bootstrap_metric_intervals,
    calculate_quantile_metrics,
    save_comparison_artifacts,
    to_jsonable,
)
from energy_consumption.training import (
    fit_selected_model,
    get_search_space,
    search_model,
)

DEFAULT_N_ITER = 12
PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RESULTS_DIR = PROJECT_ROOT / "results"


def run_comparison(
    *,
    coverage_probability: float = 0.95,
    data_path: Path = PATH_TO_METADATA,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    test_size: float = DEFAULT_TEST_SIZE,
    cv_folds: int = DEFAULT_CV_FOLDS,
    n_iter: int = DEFAULT_N_ITER,
    random_state: int = DEFAULT_RANDOM_STATE,
    split_strategy: SplitStrategy = SplitStrategy.RANDOM,
    n_jobs: int = 1,
) -> Path:
    """Tune, fit, compare, and persist both model families; return run directory."""
    if not 0 < coverage_probability < 1:
        raise ValueError("coverage_probability must be strictly between 0 and 1")
    if n_iter < 1:
        raise ValueError("n_iter must be at least 1")
    split_strategy = SplitStrategy(split_strategy)
    data_path = Path(data_path).resolve()
    results_dir = Path(results_dir).resolve()
    if not data_path.is_file():
        raise FileNotFoundError(f"Metadata CSV not found: {data_path}")

    prepared = load_and_prepare_metadata(data_path, include_start_time=True)
    prepared["startTime_iso"] = pd.to_datetime(
        prepared["startTime_iso"], utc=True, errors="coerce"
    )
    prepared = prepared.dropna(
        subset=[TARGET_COLUMN_NAME, "startTime_iso", *TRAINING_COLUMNS]
    ).copy()
    if prepared.empty:
        raise ValueError("No complete rows remain after preparing the metadata")

    features = prepared[TRAINING_COLUMNS]
    targets = prepared[TARGET_COLUMN_NAME].astype(float)
    dates = prepared["startTime_iso"]
    train_indices, test_indices, cv_splits = make_data_splits(
        dates,
        test_size=test_size,
        cv_folds=cv_folds,
        random_state=random_state,
        split_strategy=split_strategy,
    )
    features_train = features.iloc[train_indices]
    targets_train = targets.iloc[train_indices]
    features_test = features.iloc[test_indices]
    targets_test = targets.iloc[test_indices]
    dates_test = dates.iloc[test_indices]
    test_date_groups = dates_test.dt.normalize().to_numpy()

    config: dict[str, Any] = {
        "coverage_probability": coverage_probability,
        "training_columns": TRAINING_COLUMNS,
        "test_size": test_size,
        "cv_folds": cv_folds,
        "n_iter": n_iter,
        "random_state": random_state,
        "split_strategy": split_strategy.value,
        "n_jobs": n_jobs,
        "search_spaces": {
            model_family: to_jsonable(get_search_space(model_family))
            for model_family in ("ngboost", "hist_gradient_boosting")
        },
        "bootstrap_unit": "calendar_day",
        "bootstrap_replicates": BOOTSTRAP_REPLICATES,
        "permutation_repeats": 10,
    }
    run_fingerprint = hashlib.sha256(
        json.dumps(config, sort_keys=True).encode("utf-8")
    ).hexdigest()[:12]
    run_dir = (
        results_dir
        / f"run-coverage-{coverage_probability:.3f}-{run_fingerprint}-summary"
    )
    run_dir.mkdir(parents=True, exist_ok=True)
    memory = Memory(location=results_dir / ".cache", verbose=0)
    cached_search = memory.cache(search_model)

    family_labels = {
        "ngboost": "NGBoost",
        "hist_gradient_boosting": "HistGradientBoosting",
    }
    fitted_models = {}
    search_results = {}
    predictions = {}
    metric_rows = []

    for model_family, label in family_labels.items():
        search = cached_search(
            model_family,
            coverage_probability,
            random_state,
            n_iter,
            n_jobs,
            cv_splits,
            get_search_space(model_family),
            features_train,
            targets_train,
        )
        fitted_model = fit_selected_model(
            model_family,
            coverage_probability,
            random_state,
            search.best_params_,
            features_train,
            targets_train,
        )
        if model_family == "ngboost":
            predicted_quantile = np.asarray(
                fitted_model.pred_dist(features_test).ppf(coverage_probability)
            )
        else:
            predicted_quantile = np.asarray(fitted_model.predict(features_test))

        fitted_models[label] = fitted_model
        search_results[label] = search
        predictions[label] = predicted_quantile
        metric_rows.append(
            calculate_quantile_metrics(
                label,
                -float(search.best_score_),
                targets_test,
                predicted_quantile,
                coverage_probability,
            )
        )

    metrics = pd.DataFrame(metric_rows)
    bootstrap_intervals, pinball_difference_interval = bootstrap_metric_intervals(
        targets_test.to_numpy(),
        predictions,
        coverage_probability,
        test_date_groups,
        random_state,
    )
    for row_index, label in enumerate(family_labels.values()):
        metrics.loc[row_index, "test_pinball_ci_low"] = bootstrap_intervals[label][
            "pinball"
        ][0]
        metrics.loc[row_index, "test_pinball_ci_high"] = bootstrap_intervals[label][
            "pinball"
        ][1]
        metrics.loc[row_index, "observed_coverage_ci_low"] = bootstrap_intervals[label][
            "coverage"
        ][0]
        metrics.loc[row_index, "observed_coverage_ci_high"] = bootstrap_intervals[
            label
        ]["coverage"][1]

    save_comparison_artifacts(
        run_dir=run_dir,
        config=config,
        metrics=metrics,
        predictions=predictions,
        features_test=features_test,
        targets_test=targets_test,
        dates_test=dates_test,
        fitted_models=fitted_models,
        search_results=search_results,
        bootstrap_intervals=bootstrap_intervals,
        pinball_difference_interval=pinball_difference_interval,
        train_samples=len(train_indices),
        train_end=dates.iloc[train_indices].max().isoformat(),
        holdout_start=dates_test.min().isoformat(),
    )

    print(metrics.round(4).to_string(index=False))
    print(
        "Paired pinball-loss difference CI (NGBoost - HistGradientBoosting): "
        f"{pinball_difference_interval}"
    )
    print(f"Results written to: {run_dir}")
    return run_dir
