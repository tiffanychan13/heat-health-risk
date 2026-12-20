"""Evaluation helpers: per-season tables, calibration, budgets and block bootstrap."""

import numpy as np
import pandas as pd

from heatrisk.policies import budgeted_threshold, confusion, decision_loss, episodes, tau, top_k


def per_season(a, y, season, c: float = 5.0) -> pd.DataFrame:
    rows = []
    for s in np.unique(season):
        m = np.asarray(season) == s
        rows.append(dict(season=s, n_days=int(m.sum()), **confusion(np.asarray(a)[m], np.asarray(y)[m]),
                         loss=decision_loss(np.asarray(a)[m], np.asarray(y)[m], c)))
    df = pd.DataFrame(rows)
    tot = dict(season="total", n_days=int(df.n_days.sum()), **confusion(a, y), loss=decision_loss(a, y, c))
    return pd.concat([df, pd.DataFrame([tot])], ignore_index=True)


def reliability(p, y, bins=(0, .02, .05, .1, .2, .3, .5, .7, 1.0)) -> pd.DataFrame:
    """Observed frequency vs mean forecast in fixed probability bins."""
    p, y = np.asarray(p), np.asarray(y)
    b = pd.cut(p, bins, include_lowest=True)
    g = pd.DataFrame({"bin": b, "p": p, "y": y}).groupby("bin", observed=True)
    out = g.agg(n=("y", "size"), mean_p=("p", "mean"), obs=("y", "mean"), events=("y", "sum")).reset_index()
    # Wilson 95% interval for the observed frequency in each bin
    z, n, k = 1.96, out["n"], out["events"]
    ph = k / n
    centre = (ph + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * np.sqrt(ph * (1 - ph) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    out["lo"], out["hi"] = centre - half, centre + half
    return out


def calibration_line(p, y):
    """Calibration intercept and slope: logistic regression of y on logit(p)."""
    from sklearn.linear_model import LogisticRegression
    lp = np.log(np.clip(p, 1e-6, 1 - 1e-6) / (1 - np.clip(p, 1e-6, 1 - 1e-6))).reshape(-1, 1)
    m = LogisticRegression(C=1e6, max_iter=1000).fit(lp, y)
    return float(m.intercept_[0]), float(m.coef_[0, 0])


def threshold_for_budget(p_train, season_train, k: float) -> float:
    """Probability cutoff that would have produced about k activations per
    season on the training seasons (used to set a prospective budgeted rule)."""
    p = np.sort(np.asarray(p_train))[::-1]
    n_seasons = len(np.unique(season_train))
    idx = int(round(k * n_seasons)) - 1
    return float(p[min(max(idx, 0), len(p) - 1)])


def budget_curve(scores: dict, y, season, ks, c: float = 5.0) -> pd.DataFrame:
    """Retrospective top-k detection and false alarms for several risk scores."""
    rows = []
    for name, s in scores.items():
        for k in ks:
            a = top_k(s, season, k)
            cf = confusion(a, y)
            rows.append(dict(score=name, k=k, caught=cf["tp"], false_alarms=cf["fp"],
                             recall=cf["recall"], loss=decision_loss(a, y, c)))
    return pd.DataFrame(rows)


def season_blocks(t, season, length: int = 7) -> np.ndarray:
    """Calendar-week blocks within each season (heat waves rarely span blocks)."""
    t = pd.DatetimeIndex(t)
    start = pd.to_datetime(pd.Series(season).astype(str) + "-05-01").values
    return np.asarray(season) * 100 + ((t.values - start) // np.timedelta64(1, "D")) // length


def block_bootstrap(stat, blocks, season, n_boot: int = 2000, seed: int = 5971):
    """Resample whole blocks with replacement within each season.

    ``stat(idx)`` returns a number computed on the rows ``idx``. Returns the
    bootstrap draws; the caller reports percentiles.
    """
    rng = np.random.default_rng(seed)
    blocks, season = np.asarray(blocks), np.asarray(season)
    by_season = {s: [np.where(blocks == b)[0] for b in np.unique(blocks[season == s])]
                 for s in np.unique(season)}
    draws = np.empty(n_boot)
    for i in range(n_boot):
        idx = np.concatenate([np.concatenate([bl[j] for j in rng.integers(0, len(bl), len(bl))])
                              for bl in by_season.values()])
        draws[i] = stat(idx)
    return draws


def episode_detection(a, y, t) -> dict:
    """Share of high-burden episodes (runs of consecutive Y = 1 days) with at
    least one activation, and with an activation on the episode's first day."""
    ep = episodes(y, t)
    a = np.asarray(a)
    ids = [e for e in np.unique(ep) if e >= 0]
    any_hit = [a[ep == e].any() for e in ids]
    first_hit = [a[np.where(ep == e)[0][0]] == 1 for e in ids]
    return dict(episodes=len(ids), any_day=int(sum(any_hit)), first_day=int(sum(first_hit)))
