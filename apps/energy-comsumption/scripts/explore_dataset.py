# %%
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.datasets import (
    PATH_TO_METADATA,
    ROAD_TIME_COLUMN_NAME,
    TARGET_COLUMN_NAME,
    load_and_prepare_metadata,
)
from scipy import stats

REPO_ROOT = Path(__file__).resolve().parents[3]
FIGURE_DIR = Path(__file__).resolve().parents[1] / "latex" / "figures"
PAPER_COLORS = ("#4477AA", "#228833", "#CC6677")
INK = "#202020"
MUTED_INK = "#666666"
PALE_INK = "#D7D7D7"


def style_axes(axis: plt.Axes) -> None:
    axis.spines["top"].set_visible(False)
    axis.spines["right"].set_visible(False)
    axis.spines["left"].set_color(MUTED_INK)
    axis.spines["bottom"].set_color(MUTED_INK)
    axis.spines["left"].set_linewidth(0.6)
    axis.spines["bottom"].set_linewidth(0.6)
    axis.tick_params(axis="both", which="major", length=2.5, width=0.6, color=MUTED_INK)


def save_paper_figure(figure: plt.Figure, filename: str) -> Path:
    FIGURE_DIR.mkdir(parents=True, exist_ok=True)
    output_path = FIGURE_DIR / filename
    figure.savefig(output_path.with_suffix(".pdf"), bbox_inches="tight")
    return output_path.with_suffix(".pdf")


def refined_fd_bins(values: np.ndarray, subdivisions: int = 2) -> np.ndarray:
    fd_edges = np.histogram_bin_edges(values, bins="fd")
    refined_bin_count = (len(fd_edges) - 1) * subdivisions
    return np.linspace(fd_edges[0], fd_edges[-1], refined_bin_count + 1)


def plot_energy_distribution(metadata: pd.DataFrame) -> Path:
    energy = metadata[TARGET_COLUMN_NAME].dropna().to_numpy(dtype=float)
    energy = energy[np.isfinite(energy)]
    if energy.size == 0:
        raise ValueError("No finite energy-consumption values are available to plot")

    mean = np.mean(energy)
    median = np.median(energy)
    figure, axis = plt.subplots(figsize=(6.2, 3.2))

    axis.hist(
        energy,
        bins=refined_fd_bins(energy),
        color="#D9E1E5",
        edgecolor="white",
        linewidth=0.5,
    )
    axis.axvline(
        median,
        color=INK,
        linewidth=1.2,
        label=f"Median: {median:.1f} kWh",
    )
    axis.axvline(
        mean,
        color="#4477AA",
        linewidth=1.2,
        linestyle="--",
        label=f"Mittelwert: {mean:.1f} kWh",
    )
    axis.legend(
        frameon=False,
        loc="upper right",
        handlelength=2.2,
        title=f"n = {energy.size:,}",
    )
    axis.set_title("Energieverbrauch je Fahrt")
    axis.set_ylabel("Anzahl Fahrten")
    axis.set_xlabel("Energieverbrauch (kWh)")
    axis.set_xlim(left=0)
    style_axes(axis)

    figure.tight_layout()
    output_path = save_paper_figure(figure, "energy-consumption-distribution")
    plt.close(figure)
    return output_path


def plot_log_energy_diagnostics(metadata: pd.DataFrame) -> Path:
    energy = metadata[TARGET_COLUMN_NAME].dropna().to_numpy(dtype=float)
    energy = energy[np.isfinite(energy) & (energy > 0)]
    if energy.size == 0:
        raise ValueError(
            "Positive energy-consumption values are required for log plots"
        )

    log_energy = np.log(energy)
    figure, axes = plt.subplots(1, 2, figsize=(7.1, 3.2))
    axes[0].hist(
        log_energy,
        bins=refined_fd_bins(log_energy),
        color="#D9E1E5",
        edgecolor="white",
        linewidth=0.5,
    )
    axes[0].set_title("Logarithmierter Energieverbrauch")
    axes[0].set_xlabel("ln(Energieverbrauch / kWh)")
    axes[0].set_ylabel("Anzahl Fahrten")

    stats.probplot(log_energy, dist="norm", plot=axes[1])
    points, reference_line = axes[1].get_lines()
    points.set(color="#4477AA", marker="o", markersize=2, linestyle="none")
    reference_line.set(color=INK, linewidth=1.0)
    axes[1].set_title("Normal-Q-Q-Diagramm von ln(E)")
    axes[1].set_xlabel("Theoretische Normalquantile")
    axes[1].set_ylabel("Beobachtete Quantile")

    for axis in axes:
        style_axes(axis)

    figure.tight_layout()
    output_path = save_paper_figure(figure, "log-energy-distribution-diagnostics")
    plt.close(figure)
    return output_path


def plot_energy_histograms_by_conditions(metadata: pd.DataFrame) -> Path:
    energy = metadata[TARGET_COLUMN_NAME]
    temperature_c = metadata["temperature_ambient_mean"] - 273.15
    temperature_groups = pd.cut(
        temperature_c,
        bins=[-np.inf, 10, 20, np.inf],
        labels=["<10 °C", "10–20 °C", "≥20 °C"],
        right=False,
    )
    conditions = [
        ("Umgebungstemperatur", temperature_c, "°C", temperature_groups),
        (
            "Fahrtdistanz",
            metadata["drivenDistance"] / 1000,
            "km",
            None,
        ),
        (
            "Mittlere Passagierzahl",
            metadata["itcs_numberOfPassengers_mean"],
            "Personen",
            None,
        ),
        (
            "Fahrtdauer",
            metadata[ROAD_TIME_COLUMN_NAME] / 3600,
            "h",
            None,
        ),
    ]

    figure, axes = plt.subplots(2, 2, figsize=(7.1, 5.2), sharex=True, sharey=True)
    axes_flat = axes.ravel()
    energy_values = energy.dropna().to_numpy(dtype=float)
    energy_bins = refined_fd_bins(energy_values)
    energy_limit = float(energy_values.max())

    for axis, (title, feature, unit, fixed_groups) in zip(axes_flat, conditions):
        frame = pd.DataFrame({"feature": feature, "energy": energy}).dropna()
        if fixed_groups is not None:
            frame["group"] = fixed_groups.loc[frame.index]
            group_values = [
                (
                    str(group_label),
                    frame.loc[frame["group"] == group_label, "energy"].to_numpy(),
                )
                for group_label in fixed_groups.cat.categories
            ]
        else:
            frame["group"] = pd.qcut(frame["feature"], q=3, duplicates="drop")
            group_values = []
            for group_index, interval in enumerate(
                frame["group"].cat.categories, start=1
            ):
                selected = frame.loc[frame["group"] == interval]
                lower = selected["feature"].min()
                upper = selected["feature"].max()
                label = f"Q{group_index}: {lower:.0f}–{upper:.0f} {unit}"
                group_values.append((label, selected["energy"].to_numpy()))

        for color, (label, values) in zip(PAPER_COLORS, group_values):
            if values.size == 0:
                continue
            axis.hist(
                values,
                bins=energy_bins,
                histtype="step",
                color=color,
                linewidth=1.1,
                label=f"{label} (n={values.size})",
            )

        axis.set_title(title, loc="left")
        axis.set_xlim(0, energy_limit)
        axis.legend(
            frameon=False,
            loc="upper right",
            fontsize=7,
            handlelength=1.3,
            labelspacing=0.2,
        )
        style_axes(axis)

    for axis in axes[1, :]:
        axis.set_xlabel("Energieverbrauch (kWh)")
    for axis in axes[:, 0]:
        axis.set_ylabel("Anzahl Fahrten")

    figure.tight_layout(h_pad=1.0, w_pad=0.8)
    output_path = save_paper_figure(figure, "energy-consumption-by-conditions")
    plt.close(figure)
    return output_path


# %%
path_to_dataset = REPO_ROOT / "dataset"

dataset_files = sorted(path_to_dataset.glob("*.csv"))
for file in dataset_files:
    print(file.name)

print(f"Number of files: {len(dataset_files)}")
# %%
# Load an example file
example_file = dataset_files[0]
print(f"Loading file {example_file.name}")
example_df = pd.read_csv(example_file)
print(example_df.info())
print(example_df.columns)
print(example_df.tail(5))
# %%
# Check the time range of one file
example_df["time"] = pd.to_datetime(example_df["time_iso"])
min_time = example_df["time"].min()
max_time = example_df["time"].max()
print(f"timerange of example file: {min_time} - {max_time}")
print(f"duration: {max_time - min_time}")

# %%
# Plot the power demand over time for one file
example_df.plot(x="time", y="electric_powerDemand")
# %%
# Plot the temperature over time for one file
example_df.plot(x="time", y="temperature_ambient")
# %%
# Descriptive plots for the trip-level target distribution
metadata_df = load_and_prepare_metadata(PATH_TO_METADATA.resolve())
print(metadata_df[TARGET_COLUMN_NAME].describe(percentiles=[0.05, 0.5, 0.95]))
print("Skewness:", metadata_df[TARGET_COLUMN_NAME].skew())
print("Kurtosis:", metadata_df[TARGET_COLUMN_NAME].kurtosis())

paper_figures = [
    plot_energy_distribution(metadata_df),
    plot_log_energy_diagnostics(metadata_df),
    plot_energy_histograms_by_conditions(metadata_df),
]
print("Paper-ready figures:")
for figure_path in paper_figures:
    print(figure_path)
plt.show()
# %%
print(metadata_df["busNumber"].unique())
# %%
print(metadata_df["busRoute"].unique())
# %%
