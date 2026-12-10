"""Render a portable preview from the same SQL outputs used by Power BI."""

import csv
from calendar import month_abbr
from collections import defaultdict
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter

from build_data import ROOT

INK = "#17354D"
MUTED = "#4E6376"
TEAL = "#087F80"
BLUE = "#52739A"
GRID = "#DCE5ED"


def main():
    slices = defaultdict(list)
    with (ROOT / "results" / "scheduling_kpis.csv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            slices[row["slice"]].append(row)
    with (ROOT / "results" / "appointment_fact.csv").open(encoding="utf-8", newline="") as handle:
        lead = median(int(row["lead_days"]) for row in csv.DictReader(handle))
    overall = slices["overall"][0]

    fig = plt.figure(figsize=(12.8, 8.6), facecolor="#F2F6FA")
    fig.text(0.055, 0.948, "Ambulatory scheduling", color=INK, size=28, weight="bold")
    fig.text(0.056, 0.915, "January–December 2025  /  Synthetic appointment data", color=MUTED, size=11)
    cards = [
        ("Appointments", f'{int(overall["appointments"]):,}'),
        ("No-show rate", f'{float(overall["no_show_pct"]):.1f}%'),
        ("Cancellation rate", f'{float(overall["cancellation_pct"]):.1f}%'),
        ("Median booking lead", f"{lead:g} days"),
    ]
    for index, (label, value) in enumerate(cards):
        card = fig.add_axes([0.055 + 0.23 * index, 0.776, 0.204, 0.102], facecolor="white")
        card.set(xticks=[], yticks=[])
        for spine in card.spines.values():
            spine.set_visible(False)
        card.text(0.08, 0.72, label, color=MUTED, size=10)
        card.text(0.08, 0.20, value, color=INK, size=23, weight="bold")

    grid = fig.add_gridspec(2, 2, left=0.063, right=0.935, bottom=0.105, top=0.717,
                            wspace=0.31, hspace=0.47, width_ratios=[1.25, 1])
    axes = grid.subplots()
    for axis in axes.flat:
        axis.set_axisbelow(True)
        axis.spines[["right", "top", "left", "bottom"]].set_visible(False)
        axis.tick_params(colors=MUTED, labelsize=9, length=0)
        axis.title.set_color(INK)

    trend = axes[0, 0]
    months = slices["month"]
    labels = [month_abbr[int(row["group_name"][-2:])] for row in months]
    trend.plot(labels, [float(row["no_show_pct"]) for row in months],
               marker="o", ms=3.5, lw=2.2, color=TEAL, label="No-show")
    trend.plot(labels, [float(row["cancellation_pct"]) for row in months],
               marker="o", ms=3.5, lw=2.2, color=BLUE, label="Cancellation")
    trend.set_title("Monthly appointment outcomes", loc="left", weight="bold", pad=12)
    trend.set_ylim(0, 17)
    trend.yaxis.set_major_formatter(PercentFormatter(100))
    trend.grid(axis="y", color=GRID)
    trend.legend(frameon=False, loc="lower left", fontsize=8, ncol=2)

    def horizontal(axis, group, title):
        rows = sorted(slices[group], key=lambda row: float(row["no_show_pct"]))
        values = [float(row["no_show_pct"]) for row in rows]
        bars = axis.barh([row["group_name"] for row in rows], values,
                         color=[BLUE] * (len(rows) - 1) + [TEAL], height=0.58)
        axis.bar_label(bars, [f"{value:.1f}%" for value in values], padding=4, fontsize=9, color=INK)
        axis.set_title(title, loc="left", weight="bold", pad=12)
        axis.set_xlim(0, 19)
        axis.set_xticks([0, 5, 10, 15])
        axis.xaxis.set_major_formatter(PercentFormatter(100))
        axis.grid(axis="x", color=GRID)

    horizontal(axes[0, 1], "clinic", "No-show rate by clinic")
    horizontal(axes[1, 1], "visit_type", "No-show rate by visit type")

    lead_chart = axes[1, 0]
    bands = slices["lead_time"]
    rates = [float(row["no_show_pct"]) for row in bands]
    bars = lead_chart.bar([row["group_name"] for row in bands], rates,
                          color=[BLUE] * (len(bands) - 1) + [TEAL], width=0.58)
    lead_chart.bar_label(bars, [f"{rate:.1f}%" for rate in rates], padding=3, fontsize=9, color=INK)
    lead_chart.set_title("No-show rate by booking lead time", loc="left", weight="bold", pad=12)
    lead_chart.set_ylim(0, 19)
    lead_chart.set_yticks([0, 5, 10, 15])
    lead_chart.yaxis.set_major_formatter(PercentFormatter(100))
    lead_chart.grid(axis="y", color=GRID)

    fig.text(0.056, 0.035, "No-show rate = no-shows ÷ (fulfilled appointments + no-shows).  "
             "The differences reflect the simulation.", color=MUTED, size=9)
    destination = ROOT / "docs"
    destination.mkdir(exist_ok=True)
    fig.savefig(destination / "dashboard-preview.png", dpi=135, facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    main()
