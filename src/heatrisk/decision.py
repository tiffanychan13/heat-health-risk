"""Superseded by heatrisk.policies (kept so Milestone 2 notebooks still run).

The Milestone 2 cost-threshold helper. The final decision contract,
L_D(a, Y) = a(1 - Y) + c(1 - a)Y with threshold 1/(1 + c), lives in
heatrisk.policies; cost_threshold(1, c) equals policies.tau(c).
"""

import numpy as np


def cost_threshold(cost_false_alarm: float, cost_miss: float) -> float:
    """Bayes-optimal threshold: activate when p-hat >= cost_fa / (cost_fa + cost_miss)."""
    if cost_false_alarm < 0 or cost_miss < 0:
        raise ValueError("Costs must be non-negative.")
    total = cost_false_alarm + cost_miss
    if total == 0:
        raise ValueError("At least one cost must be positive.")
    return cost_false_alarm / total


def activate(p_hat, eta: float) -> np.ndarray:
    """Return a boolean array: True where activation is recommended."""
    return np.asarray(p_hat) >= eta
