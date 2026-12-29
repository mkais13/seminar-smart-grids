import pathlib
import shutil
import textwrap
import urllib.request

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from energy_consumption.optimization_data import DATASET_DIR

VBZ_BASE_URL = "https://data.stadt-zuerich.ch/dataset/vbz_fahrzeiten_ogd_2022/download"
VBZ_CACHE_DIR = DATASET_DIR / "vbz"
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
ZTBUS_LINES = ("31", "32", "33", "46", "72", "83")

COLOR_TEXT = "#191919"
COLOR_SECONDARY = "#666666"
COLOR_CHROME = "#c2c2c2"
COLOR_GRID = "#e7e7e7"
COLOR_MEAN = "#257de0"


def load_vbz_week(week_start: str, week_end: str) -> pd.DataFrame:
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
        partial_path.replace(cache_path)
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

    trips = (
        segments.groupby(["operating_date", "vehicle", "trip"], as_index=False)
        .agg(start=("start", "min"), end=("end", "max"))
        .sort_values(["operating_date", "vehicle", "start"])
    )

    vehicle_day = trips.groupby(["operating_date", "vehicle"])
    previous_end = vehicle_day["end"].cummax().groupby([trips["operating_date"], trips["vehicle"]]).shift()
    gap_seconds = trips["start"] - previous_end
    starts_new_block = gap_seconds.isna() | (gap_seconds >= pause_threshold_minutes * 60)
    trips["block"] = starts_new_block.cumsum()
    blocks = trips.groupby("block").agg(
        operating_date=("operating_date", "first"), start=("start", "min"), end=("end", "max")
    )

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
    total_minutes = int(round(hour * 60))
    return f"{total_minutes // 60 % 24:02d}:{total_minutes % 60:02d}"


def plot_active_vehicles(
    active: pd.DataFrame, title: str | None = None, save_path: pathlib.Path | None = None
) -> plt.Figure:
    day_columns = [column for column in active.columns if column != "mean"]
    within_range = active.index < active.index.max()
    hourly = active.loc[within_range, "mean"].groupby(np.floor(active.index[within_range])).mean()
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)

    ax.bar(
        hourly.index, hourly, width=1.0, align="edge", color=COLOR_MEAN,
        edgecolor="white", linewidth=1.0, zorder=3,
    )

    arrow = {"arrowstyle": "-", "color": COLOR_SECONDARY, "linewidth": 0.6, "shrinkA": 0, "shrinkB": 2}
    for first_hour, last_hour in ((5, 9), (15, 20)):
        window = hourly.loc[first_hour:last_hour]
        hour, value = window.idxmax(), window.max()
        ax.annotate(
            f"Spitze {value:.0f}", (hour + 0.5, value), xytext=(0, 22), textcoords="offset points",
            ha="center", va="bottom", fontsize=8, color=COLOR_TEXT, arrowprops=arrow,
        )
    midday_value = hourly.loc[9:14].mean()
    ax.plot([9, 15], [midday_value, midday_value], color=COLOR_SECONDARY, linewidth=0.8, linestyle=(0, (3, 2)), zorder=4)
    ax.annotate(
        f"Mittag (09–15 Uhr) Ø {midday_value:.0f}", (12, midday_value), xytext=(0, 6),
        textcoords="offset points", ha="center", va="bottom", fontsize=8, color=COLOR_TEXT,
    )

    ticks = np.arange(4, 27, 2)
    ax.set_xticks(ticks, [format_clock(tick) for tick in ticks])
    ax.set_xlim(4, 26)
    ax.set_ylim(0, hourly.max() * 1.25)
    ax.set_xlabel("Uhrzeit (Betriebstag)", color=COLOR_SECONDARY)
    ax.set_ylabel(f"Fahrzeuge im Einsatz (Mittel über {len(day_columns)} Werktage)", color=COLOR_SECONDARY)
    ax.set_axisbelow(True)
    ax.grid(axis="y", color=COLOR_GRID, linewidth=0.6)
    ax.grid(axis="x", visible=False)
    ax.spines[["top", "right"]].set_visible(False)
    ax.spines[["left", "bottom"]].set_color(COLOR_CHROME)
    ax.tick_params(colors=COLOR_CHROME, labelcolor=COLOR_SECONDARY)
    if title:
        ax.set_title(title, color=COLOR_TEXT, loc="left", fontsize=11)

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
