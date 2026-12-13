"""Quantile metrics, uncertainty estimates, plots, and result persistence."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.ticker import PercentFormatter
from sklearn.inspection import permutation_importance
from sklearn.metrics import mean_pinball_loss

from energy_consumption.training import negative_quantile_pinball_scorer

BOOTSTRAP_REPLICATES = 2000
MODEL_COLORS = {"NGBoost": "#26736b", "HistGradientBoosting": "#c35c3c"}
FEATURE_LABELS = {
    "busNumber": "Bus (codiert)",
    "busRoute": "Linie (codiert)",
    "drivenDistance": "Fahrtdistanz",
    "itcs_numberOfPassengers_mean": "Mittlere Passagierzahl",
    "month": "Monat",
    "roadTime": "Fahrtdauer",
    "status_gridIsAvailable_mean": "Oberleitungsverfügbarkeit",
    "temperature_ambient_mean": "Umgebungstemperatur",
    "weekday": "Wochentag",
}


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


def calculate_grouped_model_metrics(
    targets: np.ndarray,
    predictions: dict[str, np.ndarray],
    coverage_probability: float,
    groups: np.ndarray,
    random_state: int,
    n_bins: int = 5,
) -> pd.DataFrame:
    """Compare models on shared forecast quintiles with day-bootstrap intervals."""
    model_names = list(predictions)
    reference_prediction = np.mean(np.column_stack(list(predictions.values())), axis=1)
    assignments, bin_edges = pd.qcut(
        reference_prediction,
        q=n_bins,
        labels=False,
        retbins=True,
        duplicates="drop",
    )
    assignments = np.asarray(assignments)
    bin_values = np.unique(assignments)
    unique_groups = pd.unique(groups)
    group_indices = [np.flatnonzero(groups == group) for group in unique_groups]
    coverage_samples = {
        name: {int(value): [] for value in bin_values} for name in model_names
    }
    pinball_samples = {
        name: {int(value): [] for value in bin_values} for name in model_names
    }
    difference_samples = {int(value): [] for value in bin_values}
    rng = np.random.default_rng(random_state)

    for _ in range(BOOTSTRAP_REPLICATES):
        selected_groups = rng.integers(0, len(group_indices), size=len(group_indices))
        sample_indices = np.concatenate(
            [group_indices[index] for index in selected_groups]
        )
        for bin_value in bin_values:
            bin_indices = sample_indices[assignments[sample_indices] == bin_value]
            if not len(bin_indices):
                continue
            sample_losses = {}
            for name in model_names:
                predicted = predictions[name][bin_indices]
                actual = targets[bin_indices]
                coverage_samples[name][int(bin_value)].append(
                    np.mean(actual <= predicted)
                )
                sample_losses[name] = mean_pinball_loss(
                    actual, predicted, alpha=coverage_probability
                )
                pinball_samples[name][int(bin_value)].append(sample_losses[name])
            difference_samples[int(bin_value)].append(
                sample_losses[model_names[0]] - sample_losses[model_names[1]]
            )

    rows = []
    for bin_value in bin_values:
        bin_indices = np.flatnonzero(assignments == bin_value)
        point_losses = {
            name: mean_pinball_loss(
                targets[bin_indices],
                predictions[name][bin_indices],
                alpha=coverage_probability,
            )
            for name in model_names
        }
        point_loss_difference = (
            point_losses[model_names[0]] - point_losses[model_names[1]]
        )
        loss_difference_ci = np.quantile(
            difference_samples[int(bin_value)], [0.025, 0.975]
        )
        for name in model_names:
            coverage_ci = np.quantile(
                coverage_samples[name][int(bin_value)], [0.025, 0.975]
            )
            pinball_ci = np.quantile(
                pinball_samples[name][int(bin_value)], [0.025, 0.975]
            )
            rows.append(
                {
                    "model": name,
                    "prediction_bin": int(bin_value) + 1,
                    "samples": len(bin_indices),
                    "bin_lower_kwh": float(bin_edges[int(bin_value)]),
                    "bin_upper_kwh": float(bin_edges[int(bin_value) + 1]),
                    "mean_reference_quantile_kwh": float(
                        np.mean(reference_prediction[bin_indices])
                    ),
                    "mean_predicted_quantile_kwh": float(
                        np.mean(predictions[name][bin_indices])
                    ),
                    "observed_coverage": float(
                        np.mean(targets[bin_indices] <= predictions[name][bin_indices])
                    ),
                    "coverage_ci_low": float(coverage_ci[0]),
                    "coverage_ci_high": float(coverage_ci[1]),
                    "mean_pinball_loss_kwh": float(point_losses[name]),
                    "pinball_ci_low": float(pinball_ci[0]),
                    "pinball_ci_high": float(pinball_ci[1]),
                    "paired_loss_difference_kwh": float(point_loss_difference),
                    "paired_loss_difference_ci_low": float(loss_difference_ci[0]),
                    "paired_loss_difference_ci_high": float(loss_difference_ci[1]),
                }
            )
    return pd.DataFrame(rows)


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
    output_paths: tuple[Path, ...],
    holdout_samples: int,
) -> None:
    model_names = metrics["model"].tolist()
    figure, axes = plt.subplots(1, 2, figsize=(7.1, 3.25), sharey=True)
    positions = np.arange(len(model_names))

    for axis, metric, interval_key, title, xlabel in (
        (
            axes[0],
            "test_pinball_loss_kwh",
            "pinball",
            "Pinball-Loss (niedriger ist besser)",
            "Pinball-Loss (kWh)",
        ),
        (
            axes[1],
            "observed_coverage",
            "coverage",
            "Beobachtete Überdeckung",
            "Überdeckung",
        ),
    ):
        values = metrics[metric].to_numpy(dtype=float)
        lower = np.array([intervals[name][interval_key][0] for name in model_names])
        upper = np.array([intervals[name][interval_key][1] for name in model_names])

        for position, model_name, value, lower_bound, upper_bound in zip(
            positions, model_names, values, lower, upper
        ):
            axis.errorbar(
                value,
                position,
                xerr=np.array(
                    [[max(value - lower_bound, 0)], [max(upper_bound - value, 0)]]
                ),
                fmt="o",
                color=MODEL_COLORS[model_name],
                ecolor=MODEL_COLORS[model_name],
                capsize=2.5,
                markersize=4,
                linewidth=1.0,
            )
            axis.annotate(
                f"{value:.1%}" if interval_key == "coverage" else f"{value:.2f}",
                (value, position),
                xytext=(5, 0),
                textcoords="offset points",
                va="center",
                fontsize=8,
                color=MODEL_COLORS[model_name],
            )

        axis.set_yticks(positions, model_names)
        axis.set_ylim(len(model_names) - 0.5, -0.5)
        axis.set_title(title)
        axis.set_xlabel(xlabel)
        axis.grid(False)
        axis.tick_params(axis="both", length=2.5, width=0.6, color="#666666")
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color("#666666")
        axis.spines["bottom"].set_color("#666666")
        for tick, model_name in zip(axis.get_yticklabels(), model_names):
            tick.set_color(MODEL_COLORS[model_name])

        span = max(float(upper.max() - lower.min()), 1e-6)
        axis.set_xlim(
            max(0, float(lower.min()) - 0.08 * span), float(upper.max()) + 0.16 * span
        )

        if interval_key == "coverage":
            axis.axvline(
                coverage_probability,
                color="#444444",
                linestyle=(0, (3, 2)),
                linewidth=0.9,
            )
            axis.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
            axis.text(
                0.98,
                0.04,
                f"Soll {coverage_probability:.0%}",
                transform=axis.transAxes,
                ha="right",
                va="bottom",
                fontsize=8,
                color="#444444",
            )

    figure.text(
        0.5,
        0.02,
        f"n = {holdout_samples} Fahrten; Fehlerbalken: 95-%-Perzentilintervalle, Bootstrap nach Kalendertag.",
        ha="center",
        fontsize=7.5,
        color="#444444",
    )
    figure.tight_layout(rect=(0, 0.09, 1, 1), w_pad=1.1)
    for output_path in output_paths:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output_path, bbox_inches="tight")
    plt.close(figure)


def save_grouped_model_diagnostics_plot(
    grouped_metrics: pd.DataFrame,
    coverage_probability: float,
    output_paths: tuple[Path, ...],
) -> None:
    model_names = grouped_metrics["model"].drop_duplicates().tolist()
    bin_values = sorted(grouped_metrics["prediction_bin"].unique())
    bin_means = (
        grouped_metrics[grouped_metrics["model"] == model_names[0]]
        .set_index("prediction_bin")
        .reindex(bin_values)["mean_reference_quantile_kwh"]
        .to_numpy(dtype=float)
    )
    bin_spacing = float(np.diff(bin_means).min()) if len(bin_means) > 1 else 0.0
    offsets = (np.arange(len(model_names)) - (len(model_names) - 1) / 2) * (
        0.08 * bin_spacing
    )
    figure, axes = plt.subplots(1, 2, figsize=(7.1, 3.5))

    for model_name, offset in zip(model_names, offsets):
        model_data = (
            grouped_metrics[grouped_metrics["model"] == model_name]
            .set_index("prediction_bin")
            .reindex(bin_values)
        )
        values = model_data["observed_coverage"].to_numpy(dtype=float)
        lower = model_data["coverage_ci_low"].to_numpy(dtype=float)
        upper = model_data["coverage_ci_high"].to_numpy(dtype=float)
        axes[0].errorbar(
            bin_means + offset,
            values,
            yerr=np.array(
                [np.maximum(values - lower, 0), np.maximum(upper - values, 0)]
            ),
            fmt="o-",
            color=MODEL_COLORS[model_name],
            ecolor=MODEL_COLORS[model_name],
            capsize=2.5,
            markersize=4,
            linewidth=1.0,
            label=model_name,
        )

    first_model = grouped_metrics[grouped_metrics["model"] == model_names[0]]
    first_model = first_model.set_index("prediction_bin").reindex(bin_values)
    differences = first_model["paired_loss_difference_kwh"].to_numpy(dtype=float)
    difference_lower = first_model["paired_loss_difference_ci_low"].to_numpy(
        dtype=float
    )
    difference_upper = first_model["paired_loss_difference_ci_high"].to_numpy(
        dtype=float
    )
    axes[1].errorbar(
        bin_means,
        differences,
        yerr=np.array(
            [
                np.maximum(differences - difference_lower, 0),
                np.maximum(difference_upper - differences, 0),
            ]
        ),
        fmt="o-",
        color="#3d596d",
        ecolor="#3d596d",
        capsize=2.5,
        markersize=4,
        linewidth=1.0,
    )

    axes[0].axhline(
        coverage_probability,
        color="#444444",
        linestyle=(0, (3, 2)),
        linewidth=0.9,
    )
    axes[0].set_ylim(0.7, 1.0)
    axes[0].yaxis.set_major_formatter(PercentFormatter(1, decimals=0))
    axes[0].set_ylabel("Beobachtete Überdeckung")
    axes[0].set_title("Kalibrierung")
    axes[1].axhline(0, color="#444444", linestyle=(0, (3, 2)), linewidth=0.9)
    axes[1].set_ylabel("Δ Pinball-Loss (kWh)")
    axes[1].set_title("Gepaarte Pinball-Loss-Differenz")
    for axis in axes:
        axis.set_xlim(
            bin_means[0] - 0.12 * (bin_means[-1] - bin_means[0]),
            bin_means[-1] + 0.12 * (bin_means[-1] - bin_means[0]),
        )
        axis.tick_params(axis="both", length=2.5, width=0.6, color="#666666")
        axis.grid(False)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color("#666666")
        axis.spines["bottom"].set_color("#666666")
    handles, labels = axes[0].get_legend_handles_labels()
    figure.legend(
        handles,
        labels,
        frameon=False,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.995),
        ncols=len(model_names),
    )
    figure.supxlabel(
        "Mittleres Prognosequantil der gemeinsamen Gruppe (kWh)",
        y=0.075,
        fontsize=8.5,
    )
    figure.text(
        0.5,
        0.02,
        "Gemeinsame Fünftel; links leicht horizontal versetzt (nur Darstellung), rechts gepaarte 95-%-Bootstrapintervalle nach Kalendertag.",
        ha="center",
        fontsize=7.5,
        color="#444444",
    )
    figure.tight_layout(rect=(0, 0.12, 1, 0.88), w_pad=1.0)
    for output_path in output_paths:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output_path, bbox_inches="tight")
    plt.close(figure)


def calculate_stratified_coverage(
    features: pd.DataFrame,
    targets: np.ndarray,
    predictions: dict[str, np.ndarray],
    dates: pd.Series,
    random_state: int,
    n_quantile_bins: int = 5,
) -> pd.DataFrame:
    """Calculate holdout coverage by operating condition with day-bootstrap CIs."""
    feature_values: dict[str, np.ndarray] = {
        name: features[name].to_numpy() for name in features.columns
    }
    strata: list[dict[str, Any]] = []

    def add_categorical_strata(
        feature: str,
        dimension: str,
        labels: dict[int, str],
    ) -> None:
        values = feature_values[feature]
        for value in sorted(pd.unique(values[~pd.isna(values)])):
            code = int(value)
            strata.append(
                {
                    "feature": dimension,
                    "group": labels.get(code, f"Code {code}"),
                    "mask": values == value,
                    "range_lower": np.nan,
                    "range_upper": np.nan,
                    "unit": "",
                }
            )

    add_categorical_strata("busNumber", "Bus", {0: "183", 1: "208"})
    add_categorical_strata(
        "busRoute",
        "Linie",
        {
            0: "ohne Linienangabe",
            1: "31",
            2: "32",
            3: "33",
            4: "46",
            5: "72",
            6: "83",
            7: "N1",
            8: "N2",
            9: "N4",
        },
    )

    month_names = (
        "Januar",
        "Februar",
        "März",
        "April",
        "Mai",
        "Juni",
        "Juli",
        "August",
        "September",
        "Oktober",
        "November",
        "Dezember",
    )
    month_values = feature_values["month"].astype(int)
    for month in sorted(pd.unique(month_values)):
        strata.append(
            {
                "feature": "Monat",
                "group": month_names[month - 1],
                "mask": month_values == month,
                "range_lower": np.nan,
                "range_upper": np.nan,
                "unit": "",
            }
        )

    seasons = (
        ("Winter", (12, 1, 2)),
        ("Frühling", (3, 4, 5)),
        ("Sommer", (6, 7, 8)),
        ("Herbst", (9, 10, 11)),
    )
    for season, months in seasons:
        mask = np.isin(month_values, months)
        if mask.any():
            strata.append(
                {
                    "feature": "Jahreszeit",
                    "group": season,
                    "mask": mask,
                    "range_lower": np.nan,
                    "range_upper": np.nan,
                    "unit": "",
                }
            )

    numeric_features = (
        ("drivenDistance", "Fahrtdistanz", 1000, "km"),
        ("temperature_ambient_mean", "Umgebungstemperatur", 1, "°C"),
    )
    for feature, dimension, scale, unit in numeric_features:
        values = feature_values[feature].astype(float) / scale
        if feature == "temperature_ambient_mean":
            values = values - 273.15
        bin_codes, bin_edges = pd.qcut(
            values,
            q=n_quantile_bins,
            labels=False,
            retbins=True,
            duplicates="drop",
        )
        bin_codes = np.asarray(bin_codes)
        for bin_code in np.unique(bin_codes):
            bin_index = int(bin_code)
            lower = float(bin_edges[bin_index])
            upper = float(bin_edges[bin_index + 1])
            format_value = lambda value: f"{value:.1f}".replace(".", ",")
            strata.append(
                {
                    "feature": dimension,
                    "group": (
                        f"{bin_index + 1}. Fünftel "
                        f"({format_value(lower)}–{format_value(upper)} {unit})"
                    ),
                    "mask": bin_codes == bin_code,
                    "range_lower": lower,
                    "range_upper": upper,
                    "unit": unit,
                }
            )

    unique_days = pd.unique(
        pd.DatetimeIndex(pd.to_datetime(dates, utc=True)).normalize()
    )
    day_indices = [
        np.flatnonzero(
            pd.DatetimeIndex(pd.to_datetime(dates, utc=True)).normalize() == day
        )
        for day in unique_days
    ]
    bootstrap_samples = [{name: [] for name in predictions} for _ in strata]
    valid_replicates = np.zeros(len(strata), dtype=int)
    rng = np.random.default_rng(random_state)

    for _ in range(BOOTSTRAP_REPLICATES):
        selected_days = rng.integers(0, len(day_indices), size=len(day_indices))
        sample_indices = np.concatenate([day_indices[index] for index in selected_days])
        for stratum_index, stratum in enumerate(strata):
            group_indices = sample_indices[stratum["mask"][sample_indices]]
            if not len(group_indices):
                continue
            valid_replicates[stratum_index] += 1
            for name, predicted in predictions.items():
                bootstrap_samples[stratum_index][name].append(
                    np.mean(targets[group_indices] <= predicted[group_indices])
                )

    rows = []
    for stratum_index, stratum in enumerate(strata):
        indices = np.flatnonzero(stratum["mask"])
        for name, predicted in predictions.items():
            interval = np.quantile(
                bootstrap_samples[stratum_index][name], [0.025, 0.975]
            )
            rows.append(
                {
                    "feature": stratum["feature"],
                    "group": stratum["group"],
                    "range_lower": stratum["range_lower"],
                    "range_upper": stratum["range_upper"],
                    "unit": stratum["unit"],
                    "model": name,
                    "samples": len(indices),
                    "observed_coverage": float(
                        np.mean(targets[indices] <= predicted[indices])
                    ),
                    "coverage_ci_low": float(interval[0]),
                    "coverage_ci_high": float(interval[1]),
                    "valid_bootstrap_replicates": int(valid_replicates[stratum_index]),
                }
            )
    return pd.DataFrame(rows)


def save_stratified_coverage_plot(
    stratified_metrics: pd.DataFrame,
    coverage_probability: float,
    output_paths: tuple[Path, ...],
) -> None:
    model_names = stratified_metrics["model"].drop_duplicates().tolist()
    feature_names = stratified_metrics["feature"].drop_duplicates().tolist()
    figure, axes = plt.subplots(3, 2, figsize=(7.1, 8.5), sharex=True)
    flat_axes = axes.ravel()
    offsets = (np.arange(len(model_names)) - (len(model_names) - 1) / 2) * 0.18

    for feature_index, (axis, feature) in enumerate(zip(flat_axes, feature_names)):
        feature_data = stratified_metrics[stratified_metrics["feature"] == feature]
        first_model = feature_data[feature_data["model"] == model_names[0]]
        groups = first_model["group"].tolist()
        group_counts = first_model["samples"].tolist()
        positions = np.arange(len(groups), dtype=float)

        for model_name, offset in zip(model_names, offsets):
            model_data = (
                feature_data[feature_data["model"] == model_name]
                .set_index("group")
                .reindex(groups)
            )
            values = model_data["observed_coverage"].to_numpy(dtype=float)
            lower = model_data["coverage_ci_low"].to_numpy(dtype=float)
            upper = model_data["coverage_ci_high"].to_numpy(dtype=float)
            axis.errorbar(
                values,
                positions + offset,
                xerr=np.array(
                    [np.maximum(values - lower, 0), np.maximum(upper - values, 0)]
                ),
                fmt="o",
                color=MODEL_COLORS[model_name],
                ecolor=MODEL_COLORS[model_name],
                capsize=2,
                markersize=3.5,
                linewidth=0.8,
                label=model_name,
            )

        axis.set_yticks(
            positions,
            [f"{group} (n={count})" for group, count in zip(groups, group_counts)],
        )
        axis.set_ylim(len(groups) - 0.5, -0.5)
        axis.set_xlim(0, 1)
        axis.xaxis.set_major_formatter(PercentFormatter(1, decimals=0))
        axis.axvline(
            coverage_probability,
            color="#444444",
            linestyle=(0, (3, 2)),
            linewidth=0.8,
            label=f"Nominale Überdeckung ({coverage_probability:.0%})",
        )
        axis.set_title(feature, fontsize=9)
        axis.tick_params(
            axis="both", length=2, width=0.6, color="#666666", labelsize=6.5
        )
        axis.grid(False)
        axis.spines["top"].set_visible(False)
        axis.spines["right"].set_visible(False)
        axis.spines["left"].set_color("#666666")
        axis.spines["bottom"].set_color("#666666")
        if feature_index // 2 == 2:
            axis.set_xlabel("Empirische Überdeckung", fontsize=8)

    handles, labels = flat_axes[0].get_legend_handles_labels()
    figure.legend(
        handles,
        labels,
        frameon=False,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.99),
        ncols=len(labels),
    )
    figure.text(
        0.5,
        0.02,
        "Punkte: empirische Überdeckung; Fehlerbalken: 95-%-Bootstrapintervalle nach Kalendertag; n steht in den Gruppenlabels.",
        ha="center",
        fontsize=7,
        color="#444444",
    )
    figure.tight_layout(rect=(0, 0.05, 1, 0.95), h_pad=1.0, w_pad=0.7)
    for output_path in output_paths:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output_path, bbox_inches="tight")
    plt.close(figure)


def save_permutation_importance_plot(
    importance_frame: pd.DataFrame,
    coverage_probability: float,
    holdout_samples: int,
    output_paths: tuple[Path, ...],
) -> None:
    model_names = importance_frame.columns.tolist()
    feature_names = (
        importance_frame.abs().max(axis=1).sort_values(ascending=False).index.tolist()
    )
    positions = np.arange(len(feature_names))
    offsets = (np.arange(len(model_names)) - (len(model_names) - 1) / 2) * 0.28
    figure, axis = plt.subplots(figsize=(7.1, 4.15))

    for model_name, offset in zip(model_names, offsets):
        axis.barh(
            positions + offset,
            importance_frame.loc[feature_names, model_name],
            height=0.24,
            color=MODEL_COLORS[model_name],
            label=model_name,
        )

    axis.axvline(0, color="#444444", linewidth=0.8)
    axis.set_yticks(
        positions,
        [FEATURE_LABELS.get(name, name) for name in feature_names],
    )
    axis.set_ylim(len(feature_names) - 0.5, -0.5)
    axis.set_xlabel("Änderung des Pinball-Losses durch Permutation (kWh)")
    axis.set_title(f"Permutationswichtigkeit des {coverage_probability:.0%}-Quantils")
    axis.tick_params(axis="both", length=2.5, width=0.6, color="#666666")
    axis.grid(False)
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.spines["left"].set_color("#666666")
    axis.spines["bottom"].set_color("#666666")
    figure.legend(
        frameon=False,
        loc="upper center",
        bbox_to_anchor=(0.5, 0.98),
        ncols=len(model_names),
    )
    figure.text(
        0.5,
        0.025,
        f"Mittel aus zehn Permutationen; n = {holdout_samples}. Positive Werte bedeuten höheren Testverlust; keine kausale Interpretation.",
        ha="center",
        fontsize=7.5,
        color="#444444",
    )
    figure.tight_layout(rect=(0, 0.09, 1, 0.91))
    for output_path in output_paths:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        figure.savefig(output_path, bbox_inches="tight")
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
    paper_figures_dir = Path(__file__).resolve().parents[2] / "latex" / "figures"
    paper_figures_dir.mkdir(parents=True, exist_ok=True)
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
    grouped_metrics = calculate_grouped_model_metrics(
        targets_test.to_numpy(),
        predictions,
        config["coverage_probability"],
        dates_test.to_numpy(),
        config["random_state"] + 1,
    )
    grouped_metrics.to_csv(run_dir / "grouped_model_diagnostics.csv", index=False)
    stratified_metrics = calculate_stratified_coverage(
        features_test,
        targets_test.to_numpy(),
        predictions,
        dates_test,
        config["random_state"] + 2,
    )
    stratified_metrics.to_csv(run_dir / "stratified_coverage.csv", index=False)
    save_comparison_plot(
        metrics,
        bootstrap_intervals,
        config["coverage_probability"],
        (
            run_dir / "comparison.pdf",
            paper_figures_dir / "quantile-model-comparison.pdf",
        ),
        len(targets_test),
    )
    save_grouped_model_diagnostics_plot(
        grouped_metrics,
        config["coverage_probability"],
        (
            run_dir / "grouped-model-diagnostics.pdf",
            paper_figures_dir / "grouped-model-diagnostics.pdf",
        ),
    )
    save_stratified_coverage_plot(
        stratified_metrics,
        config["coverage_probability"],
        (
            run_dir / "stratified-coverage.pdf",
            paper_figures_dir / "stratified-coverage.pdf",
        ),
    )

    save_permutation_importance_plot(
        importance_frame,
        config["coverage_probability"],
        len(targets_test),
        (
            run_dir / "permutation_importance.pdf",
            paper_figures_dir / "permutation-importance.pdf",
        ),
    )

    best_parameters = {
        name: to_jsonable(search.best_params_)
        for name, search in search_results.items()
    }
    manifest = {
        **config,
        "created_at_utc": datetime.now(UTC).isoformat(),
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
