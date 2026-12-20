"""Shared figure style for the final notebook (static PNG, light surface)."""

import matplotlib.pyplot as plt

# Validated categorical slots (light mode), assigned by entity, never by rank.
MODEL = "#257de0"      # selected risk model
RULE = "#f47230"       # NYC current rule
HEAT = "#00b894"       # forecast heat-index ranking (weather-only baseline)
INK = "#191919"
INK2 = "#666666"
GRID = "#e6e6e6"


def style():
    plt.rcParams.update({
        "figure.dpi": 110, "savefig.dpi": 150, "savefig.bbox": "tight",
        "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold",
        "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
        "lines.linewidth": 2, "axes.axisbelow": True, "lines.markersize": 7, "legend.frameon": False,
    })
