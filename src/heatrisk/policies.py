"""Activation policies and the decision loss.

Decision on morning t for target day s = t + 1: a_t = 1 (activate the citywide
heat-response package for day s) or a_t = 0. Each activation is one *day of
service*; a run of consecutive activations forms an episode (reported
separately in the evaluation).

Classification loss (a retrospective prioritization score, not dollars or
cases prevented):

    L_D(a, Y) = a (1 - Y) + c (1 - a) Y

Given the 8 a.m. information I_t with p_t = P(Y_s = 1 | I_t), the expected loss
is 1 - p_t if we activate and c p_t if we do not, so the Bayes action is

    a_t* = 1{ p_t >= 1 / (1 + c) }.

A fixed cost ratio gives a fixed probability threshold; what changes from day
to day is the estimated risk p_t.
"""

import numpy as np
import pandas as pd


def tau(c: float) -> float:
    """Activation threshold implied by cost ratio c (miss : false alarm)."""
    return 1.0 / (1.0 + c)


def expected_losses(p, c):
    """(expected loss if activate, expected loss if not) at risk p."""
    p = np.asarray(p, float)
    return 1 - p, c * p


def decision_loss(a, y, c: float = 5.0) -> float:
    a, y = np.asarray(a, int), np.asarray(y, int)
    return float(np.sum(a * (1 - y) + c * (1 - a) * y))


# --- rule-based comparators (all on the same 00 UTC forecasts) -------------

def nyc_rule(d: pd.DataFrame, one_day=100.0, two_day=95.0) -> np.ndarray:
    """NYC's activation criterion applied to forecasts: heat index >= 100 F on s,
    or >= 95 F on s and on an adjacent day (two days running)."""
    s, prev, nxt = d["F_target"], d["F_prev"], d["F_next"]
    return ((s >= one_day) | ((s >= two_day) & ((prev >= two_day) | (nxt >= two_day)))).astype(int).values


def lowered_rule(d: pd.DataFrame) -> np.ndarray:
    return nyc_rule(d, one_day=95.0, two_day=90.0)


def heat_threshold(d: pd.DataFrame, h: float) -> np.ndarray:
    return (d["F_target"] >= h).astype(int).values


def best_heat_threshold(train: pd.DataFrame, y, c: float = 5.0, grid=range(80, 106)) -> float:
    """Fixed forecast-heat-index cutoff with the lowest loss on training seasons."""
    losses = {h: decision_loss(heat_threshold(train, h), y, c) for h in grid}
    return min(losses, key=losses.get)


# --- resource-constrained policies -----------------------------------------

def top_k(score, season, k: int) -> np.ndarray:
    """Retrospective bound: in each season activate the k highest-scoring days.

    Uses the whole season's scores at once, so it is not a live policy.
    """
    score, season = np.asarray(score, float), np.asarray(season)
    a = np.zeros(len(score), int)
    for s in np.unique(season):
        idx = np.where(season == s)[0]
        a[idx[np.argsort(-score[idx], kind="stable")[:k]]] = 1
    return a


def budgeted_threshold(p, season, threshold: float, k: int) -> np.ndarray:
    """Prospective policy: process days in order, activate when p >= threshold
    until k activation days have been used in the season, then stop."""
    p, season = np.asarray(p, float), np.asarray(season)
    a = np.zeros(len(p), int)
    used = {}
    for i in range(len(p)):              # rows must be in chronological order
        s = season[i]
        if p[i] >= threshold and used.get(s, 0) < k:
            a[i] = 1
            used[s] = used.get(s, 0) + 1
    return a


def confusion(a, y) -> dict:
    a, y = np.asarray(a, int), np.asarray(y, int)
    tp = int(((a == 1) & (y == 1)).sum()); fp = int(((a == 1) & (y == 0)).sum())
    fn = int(((a == 0) & (y == 1)).sum()); tn = int(((a == 0) & (y == 0)).sum())
    return dict(activations=tp + fp, tp=tp, fp=fp, fn=fn, tn=tn, high_burden=tp + fn,
                recall=tp / (tp + fn) if tp + fn else np.nan,
                precision=tp / (tp + fp) if tp + fp else np.nan)


def episodes(y, t) -> np.ndarray:
    """Label runs of consecutive high-burden days (episode id, -1 if Y = 0)."""
    y, t = np.asarray(y, int), pd.DatetimeIndex(t)
    ep, cur, prev = np.full(len(y), -1), -1, None
    for i in range(len(y)):
        if y[i]:
            if prev is None or (t[i] - t[prev]).days != 1 or not y[prev]:
                cur += 1
            ep[i] = cur
        prev = i
    return ep
