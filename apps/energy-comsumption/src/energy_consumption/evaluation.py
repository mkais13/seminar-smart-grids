"""Quantile metrics, uncertainty estimates, plots, and result persistence."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_pinball_loss

from energy_consumption.training import negative_quantile_pinball_scorer

BOOTSTRAP_REPLICATES = 2000


def to_jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(item) for item in value]
    if isinstance(value, type):
        return value.__name__
    if isinstance(value, np.generic):
        return value.item()
    if hasattr(value, "get_params"):
        return {
            "class": type(value).__name__,
            "parameters": to_jsonable(value.get_params(deep=False)),
        }
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return repr(value)


def calculate_quantile_metrics(
    model_name: str,
    cv_pinball_loss: float,
    targets: pd.Series,
    predictions: np.ndarray,
    coverage_probability: float,
) -> dict[str, Any]:
    observed_coverage = float(np.mean(targets.to_numpy() <= predictions))
    return {
        "model": model_name,
        "coverage_probability": coverage_probability,
        "cv_pinball_loss_kwh": cv_pinball_loss,
        "test_pinball_loss_kwh": float(
            mean_pinball_loss(targets, predictions, alpha=coverage_probability)
        ),
        "observed_coverage": observed_coverage,
        "coverage_error": observed_coverage - coverage_probability,
        "mean_predicted_quantile_kwh": float(np.mean(predictions)),
    }


def bootstrap_metric_intervals(
    targets: np.ndarray,
    predictions: dict[str, np.ndarray],
    coverage_probability: float,
    groups: np.ndarray,
    random_state: int,
) -> tuple[dict[str, dict[str, tuple[float, float]]], tuple[float, float]]:
    """Bootstrap test metrics by day, keeping same-day trips in the same sample."""
    rng = np.random.default_rng(random_state)
    unique_groups = pd.unique(groups)
    group_indices = [np.flatnonzero(groups == group) for group in unique_groups]
    pinball_samples = {name: [] for name in predictions}
    coverage_samples = {name: [] for name in predictions}
    difference_samples = []

    for _ in range(BOOTSTRAP_REPLICATES):
        selected_groups = rng.integers(0, len(group_indices), size=len(group_indices))
        sample_indices = np.concatenate(
            [group_indices[index] for index in selected_groups]
        )
        for name, predicted in predictions.items():
            pinball_samples[name].append(
                mean_pinball_loss(
                    targets[sample_indices],
                    predicted[sample_indices],
                    alpha=coverage_probability,
                )
            )
            coverage_samples[name].append(
                np.mean(targets[sample_indices] <= predicted[sample_indices])
            )
        model_names = list(predictions)
        difference_samples.append(
            pinball_samples[model_names[0]][-1] - pinball_samples[model_names[1]][-1]
        )

    intervals: dict[str, dict[str, tuple[float, float]]] = {}
    for name in predictions:
        intervals[name] = {
            "pinball": tuple(np.quantile(pinball_samples[name], [0.025, 0.975])),
            "coverage": tuple(np.quantile(coverage_samples[name], [0.025, 0.975])),
        }
    difference_interval = tuple(np.quantile(difference_samples, [0.025, 0.975]))
    return intervals, difference_interval


def calculate_permutation_importance(
    fitted_models: dict[str, Any],
    features: pd.DataFrame,
    targets: pd.Series,
    coverage_probability: float,
    random_state: int,
    n_jobs: int,
    n_repeats: int = 10,
) -> pd.DataFrame:
    scorer = partial(
        negative_quantile_pinball_scorer,
        coverage_probability=coverage_probability,
    )
    importance = {}
    for name, model in fitted_models.items():
        result = permutation_importance(
            model,
            features,
            targets,
            scoring=scorer,
            n_repeats=n_repeats,
            random_state=random_state,
            n_jobs=n_jobs,
        )
        importance[name] = result.importances_mean
    return pd.DataFrame(importance, index=features.columns).sort_values(
        "NGBoost", ascending=False
    )


def save_comparison_plot(
    metrics: pd.DataFrame,
    intervals: dict[str, dict[str, tuple[float, float]]],
    coverage_probability: float,
    output_path: Path,
) -> None:
    model_names = metrics["model"].tolist()
    colors = ["#26736b", "#c35c3c"]
    figure, axes = plt.subplots(1, 2, figsize=(9, 4.2))

    for axis, metric, interval_key, title, ylabel in (
        (
            axes[0],
            "test_pinball_loss_kwh",
            "pinball",
            "Holdout pinball loss",
            "Pinball loss (kWh)",
        ),
        (
            axes[1],
            "observed_coverage",
            "coverage",
            "Quantile calibration",
            "Observed coverage",
        ),
    ):
        values = metrics[metric].to_numpy()
        lower = np.array([intervals[name][interval_key][0] for name in model_names])
        upper = np.array([intervals[name][interval_key][1] for name in model_names])
        axis.bar(model_names, values, color=colors, width=0.62)
        axis.errorbar(
            np.arange(len(values)),
            values,
            yerr=np.vstack(
                (np.maximum(values - lower, 0), np.maximum(upper - values, 0))
            ),
            fmt="none",
            ecolor="#202523",
            capsize=4,
            linewidth=1.2,
        )
        axis.set_title(title)
        axis.set_ylabel(ylabel)
        axis.tick_params(axis="x", rotation=12)
        axis.grid(axis="y", alpha=0.25)
        if interval_key == "coverage":
            axis.axhline(
                coverage_probability,
                color="#202523",
                linestyle="--",
                linewidth=1.2,
                label=f"Nominal {coverage_probability:.0%}",
            )
            axis.set_ylim(0, 1.02)
            axis.legend(frameon=False)

    figure.suptitle(f"{coverage_probability:.0%} coverage quantile comparison")
    figure.tight_layout()
    figure.savefig(output_path, dpi=300, bbox_inches="tight")
    plt.close(figure)


def save_comparison_artifacts(
    *,
    run_dir: Path,
    config: dict[str, Any],
    metrics: pd.DataFrame,
    predictions: dict[str, np.ndarray],
    features_test: pd.DataFrame,
    targets_test: pd.Series,
    dates_test: pd.Series,
    fitted_models: dict[str, Any],
    search_results: dict[str, Any],
    bootstrap_intervals: dict[str, dict[str, tuple[float, float]]],
    pinball_difference_interval: tuple[float, float],
    train_samples: int,
    train_end: str,
    holdout_start: str,
) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    importance_frame = calculate_permutation_importance(
        fitted_models,
        features_test,
        targets_test,
        config["coverage_probability"],
        config["random_state"],
        config["n_jobs"],
        config["permutation_repeats"],
    )
    metrics.to_csv(run_dir / "comparison_metrics.csv", index=False)

    prediction_frame = pd.DataFrame(
        {
            "actual_kwh": targets_test.to_numpy(),
            "date": dates_test.to_numpy(),
            **{f"{name}_quantile_kwh": value for name, value in predictions.items()},
        },
        index=features_test.index,
    )
    prediction_frame.to_csv(run_dir / "holdout_predictions.csv", index_label="row")
    save_comparison_plot(
        metrics,
        bootstrap_intervals,
        config["coverage_probability"],
        run_dir / "comparison.png",
    )

    importance_figure, importance_axis = plt.subplots(figsize=(8, 5))
    importance_frame.sort_values("NGBoost").plot.barh(
        ax=importance_axis,
        color=["#26736b", "#c35c3c"],
        width=0.76,
    )
    importance_axis.axvline(0, color="#202523", linewidth=0.8)
    importance_axis.set(
        xlabel="Increase in pinball loss after permutation (kWh)",
        ylabel="",
        title=f"Feature importance at {config['coverage_probability']:.0%} coverage",
    )
    importance_axis.grid(axis="x", alpha=0.25)
    importance_figure.tight_layout()
    importance_figure.savefig(run_dir / "permutation_importance.png", dpi=300)
    plt.close(importance_figure)

    best_parameters = {
        name: to_jsonable(search.best_params_)
        for name, search in search_results.items()
    }
    manifest = {
        **config,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "train_samples": train_samples,
        "holdout_samples": len(targets_test),
        "train_end_utc": train_end,
        "holdout_start_utc": holdout_start,
        "test_pinball_loss_difference_ci": list(pinball_difference_interval),
        "best_parameters": best_parameters,
        "permutation_importance": to_jsonable(importance_frame.to_dict(orient="index")),
    }
    (run_dir / "run_manifest.json").write_text(
        json.dumps(to_jsonable(manifest), indent=2, sort_keys=True),
        encoding="utf-8",
    )
