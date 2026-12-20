"""Earlier-to-later (expanding-window) validation with nested selection.

Outer loop (what is reported): for each test season y, train on every season
before y and predict y. Inner loop (what is selected): inside the training
seasons, the model family and lambda are chosen by forward-chaining. Each
training season v >= 2022 is predicted from the seasons before it, and the
candidate with the lowest pooled log loss over those inner predictions wins.
The winner is refit on all training seasons and scores season y once.

Nothing fitted in this loop (scaling, coefficients, dispersion, lambda, model
family, heat-index cutoff for the threshold baseline) ever sees season y.
``fold_log`` records the training seasons used for every fitted object so a
test can assert this.
"""

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from sklearn.metrics import log_loss

from heatrisk.features import CONTEXT_FEATURES, OBS_WEATHER_FEATURES, ed_features
from heatrisk.models import candidates

# Cumulative information sources (feature ablation). E1 reproduces the
# Milestone 3 inputs but uses yesterday's ED count, which is NOT available at
# 8 a.m.; it is kept only to measure the size of that information advantage.
FEATURE_SETS = {
    "W1 tomorrow's forecast":       ["F_target"],
    "W2 + adjacent forecast days":  ["F_target", "F_prev", "F_next"],
    "W3 + season context":          ["F_target", "F_prev", "F_next", *CONTEXT_FEATURES],
    "W4 + observed heat yesterday": ["F_target", "F_prev", "F_next", *CONTEXT_FEATURES, *OBS_WEATHER_FEATURES],
}
WEATHER_ONLY = "W4 + observed heat yesterday"
for _k in (2, 3, 7, 1):
    FEATURE_SETS[f"E{_k} + ED history to t-{_k}"] = FEATURE_SETS[WEATHER_ONLY] + ed_features(_k)
ELIGIBLE_SETS = [s for s in FEATURE_SETS if not s.startswith("E1")]

TEST_SEASONS = (2023, 2024, 2025)    # development-era evaluation
RETRO_SEASON = 2026                  # already examined at M2/M3: retrospective only


@dataclass
class FoldResult:
    test_season: int
    train_seasons: list
    feature_set: str
    chosen: str
    inner_scores: dict
    p: np.ndarray
    index: pd.DatetimeIndex
    model: object = field(repr=False, default=None)


def _inner_score(d, y, features, kappa, train_seasons):
    """Pooled forward-chaining log loss of every candidate inside training seasons."""
    inner_val = [v for v in train_seasons if v > min(train_seasons)]
    preds = {}
    for v in inner_val:
        tr = d["season"].isin([s for s in train_seasons if s < v]).values
        va = (d["season"] == v).values
        for m in candidates(features, kappa):
            m.fit(d[tr], y[tr])
            preds.setdefault(m.name, [[], []])
            preds[m.name][0].append(y[va]); preds[m.name][1].append(m.predict_proba(d[va]))
    return {k: log_loss(np.concatenate(a), np.clip(np.concatenate(b), 1e-6, 1 - 1e-6), labels=[0, 1])
            for k, (a, b) in preds.items()}


def run_fold(d, y, features, kappa, test_season, feature_set=""):
    train_seasons = sorted(s for s in d["season"].unique() if s < test_season)
    scores = _inner_score(d, y, features, kappa, train_seasons)
    chosen = min(scores, key=scores.get)
    tr = d["season"].isin(train_seasons).values
    te = (d["season"] == test_season).values
    model = next(m for m in candidates(features, kappa) if m.name == chosen).fit(d[tr], y[tr])
    return FoldResult(test_season, train_seasons, feature_set, chosen, scores,
                      model.predict_proba(d[te]), d.index[te], model)


def expanding_window(d, y, kappa, feature_sets=FEATURE_SETS,
                     seasons=TEST_SEASONS + (RETRO_SEASON,)):
    """Run every feature set through every outer fold. Returns (preds, log).

    preds: one row per (feature_set, test day) with p and the outcome.
    log:   one row per (feature_set, fold) with the chosen candidate and the
           inner scores, i.e. the full selection record.
    """
    rows, log = [], []
    for name, feats in feature_sets.items():
        for s in seasons:
            r = run_fold(d, y, feats, kappa, s, name)
            rows.append(pd.DataFrame({"feature_set": name, "season": s, "p": r.p,
                                      "y": y[d.index.isin(r.index)]}, index=r.index))
            log.append(dict(feature_set=name, test_season=s, train=f"{r.train_seasons[0]}-{r.train_seasons[-1]}",
                            chosen=r.chosen, **{f"inner_{k}": v for k, v in r.inner_scores.items()}))
    return pd.concat(rows), pd.DataFrame(log)


def select_workflow(log: pd.DataFrame, eligible=ELIGIBLE_SETS) -> pd.DataFrame:
    """The deployable pipeline: per fold, the eligible feature set and model
    with the lowest inner log loss (chosen without looking at the test season)."""
    inner_cols = [c for c in log.columns if c.startswith("inner_")]
    L = log[log["feature_set"].isin(eligible)].copy()
    L["best_inner"] = L[inner_cols].min(axis=1)
    return L.loc[L.groupby("test_season")["best_inner"].idxmin(), ["test_season", "feature_set", "chosen", "best_inner"]]
