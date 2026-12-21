"""Model construction, tuning, and final fitting helpers."""

from __future__ import annotations

from functools import partial
from typing import Any

import numpy as np
import pandas as pd
from ngboost import NGBRegressor
from ngboost.distns import Laplace, LogNormal, Normal
from ngboost.scores import CRPScore, LogScore
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.metrics import mean_pinball_loss
from sklearn.model_selection import RandomizedSearchCV
from sklearn.tree import DecisionTreeRegressor


def negative_quantile_pinball_scorer(
    estimator: Any,
    features: pd.DataFrame,
    targets: pd.Series,
    coverage_probability: float,
) -> float:
    """Return negative pinball loss so sklearn can maximize the score."""
    if isinstance(estimator, NGBRegressor):
        predictions = estimator.pred_dist(features).ppf(coverage_probability)
    else:
        predictions = estimator.predict(features)
    return -mean_pinball_loss(targets, predictions, alpha=coverage_probability)


def build_estimator(
    model_family: str,
    coverage_probability: float,
    random_state: int,
    parameters: dict[str, Any] | None = None,
) -> Any:
    """Create either model family with the shared target coverage probability."""
    parameters = dict(parameters or {})
    if model_family == "hist_gradient_boosting":
        return HistGradientBoostingRegressor(
            loss="quantile",
            quantile=coverage_probability,
            random_state=random_state,
            **parameters,
        )
    if model_family == "ngboost":
        return NGBRegressor(verbose=False, random_state=random_state, **parameters)
    raise ValueError(f"Unknown model family: {model_family}")


def get_search_space(model_family: str) -> dict[str, list[Any]]:
    if model_family == "hist_gradient_boosting":
        return {
            "learning_rate": [0.05, 0.1, 0.2],
            "max_leaf_nodes": [15, 31, 63],
            "min_samples_leaf": [5, 10, 20, 30, 50],
            "max_iter": [100, 250, 500],
        }
    if model_family == "ngboost":
        return {
            "Dist": [Normal, LogNormal, Laplace],
            "Score": [LogScore, CRPScore],
            "minibatch_frac": [0.5, 0.8, 1.0],
            "Base": [
                DecisionTreeRegressor(max_depth=2, min_samples_leaf=10),
                DecisionTreeRegressor(max_depth=3, min_samples_leaf=20),
                DecisionTreeRegressor(max_depth=4, min_samples_leaf=30),
            ],
            "early_stopping_rounds": [10, 20],
            "learning_rate": [0.005, 0.01, 0.03],
            "n_estimators": [200, 400, 600],
            "col_sample": [0.7, 0.85, 1.0],
        }
    raise ValueError(f"Unknown model family: {model_family}")


def search_model(
    model_family: str,
    coverage_probability: float,
    random_state: int,
    n_iter: int,
    n_jobs: int,
    cv_splits: list[tuple[np.ndarray, np.ndarray]],
    search_space: dict[str, list[Any]],
    features: pd.DataFrame,
    targets: pd.Series,
) -> RandomizedSearchCV:
    scorer = partial(
        negative_quantile_pinball_scorer,
        coverage_probability=coverage_probability,
    )
    search = RandomizedSearchCV(
        estimator=build_estimator(model_family, coverage_probability, random_state),
        param_distributions=search_space,
        n_iter=n_iter,
        scoring=scorer,
        cv=cv_splits,
        n_jobs=n_jobs,
        random_state=random_state,
        refit=False,
        error_score="raise",
        return_train_score=False,
    )
    search.fit(features, targets)
    return search


def fit_selected_model(
    model_family: str,
    coverage_probability: float,
    random_state: int,
    parameters: dict[str, Any],
    features: pd.DataFrame,
    targets: pd.Series,
) -> Any:
    return build_estimator(
        model_family,
        coverage_probability,
        random_state,
        parameters,
    ).fit(features, targets)
