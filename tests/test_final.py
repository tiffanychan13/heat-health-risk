"""Tests for the final workflow. Each targets a different failure mode:

* expected-loss example   -> the code implements the decision contract;
* timestamp assertions    -> every input was published before 8 a.m.;
* fold isolation          -> no test-season data is used to fit anything;
* policy logic            -> rules and budgets behave as described.
"""

import numpy as np
import pandas as pd
import pytest

from heatrisk.data import load_ed, load_heat_alerts, load_mos
from heatrisk.features import (ED_RELEASE_LAG, WEATHER_FEATURES, build_eligible_table,
                               check_eligibility, ed_features)
from heatrisk.policies import (budgeted_threshold, decision_loss, expected_losses, nyc_rule,
                               tau, top_k)
from heatrisk.validation import FEATURE_SETS, run_fold
from heatrisk.vintages import asof, load_vintages


@pytest.fixture(scope="module")
def table():
    return build_eligible_table(load_ed(), load_mos(), load_heat_alerts())


# --- decision contract: hand-checked example (professor's M3 numbers) -------

def test_expected_loss_example_c5():
    act, wait = expected_losses(0.31, 5)
    assert act == pytest.approx(0.69) and wait == pytest.approx(1.55)
    assert 0.31 >= tau(5)                       # activate


def test_expected_loss_example_c1_reverses():
    act, wait = expected_losses(0.31, 1)
    assert wait == pytest.approx(0.31) and wait < act
    assert 0.31 < tau(1)                        # do not activate


def test_threshold_is_where_expected_losses_cross():
    for c in (1, 2, 5, 10, 20):
        act, wait = expected_losses(tau(c), c)
        assert act == pytest.approx(wait)


def test_decision_loss_counts():
    a = [1, 1, 0, 0]; y = [1, 0, 1, 0]
    assert decision_loss(a, y, c=5) == 1 + 5


# --- information eligibility: timestamps ------------------------------------

def test_forecasts_issued_before_decision(table):
    assert (table["fc_issued_utc"] < table["decision_utc"]).all()
    # 00 UTC run = 8 p.m. EDT the evening before: 12 hours of margin
    gap = (table["decision_utc"] - table["fc_issued_utc"]).dt.total_seconds() / 3600
    assert gap.min() >= 11


def test_ed_feature_eligibility_rule(table):
    check_eligibility(table, WEATHER_FEATURES + ed_features(2) + ["H_lag1", "day_of_season"])
    with pytest.raises(AssertionError):
        check_eligibility(table, ed_features(1))


def test_published_ed_never_includes_yesterday_at_8am():
    """Across every archived version, the newest count visible at 8 a.m. on day t
    is for t-2 or earlier. This is the evidence behind ED_RELEASE_LAG."""
    v = load_vintages()
    days = pd.date_range("2022-05-15", "2026-09-30")
    days = days[days.month.isin([5, 6, 7, 8, 9])]
    a = asof(v, days).dropna()
    assert (a["stale"] >= ED_RELEASE_LAG).all()


def test_no_version_published_before_8am():
    v = load_vintages()
    pub = v["pub"].drop_duplicates()
    assert (pub.dt.hour >= 8).all()


# --- fold isolation -----------------------------------------------------------

def test_test_season_outcomes_do_not_change_predictions(table):
    feats = FEATURE_SETS["W3 + season context"]
    d = table.dropna(subset=feats).copy()
    y = (d["N_target"] >= 14).astype(int).values
    r1 = run_fold(d, y, feats, 14.0, 2025)
    d2 = d.copy(); y2 = y.copy()
    test = (d2["season"] == 2025).values
    rng = np.random.default_rng(0)
    y2[test] = rng.integers(0, 2, test.sum())                     # scramble test outcomes
    d2.loc[test, "N_target"] = rng.integers(0, 100, test.sum())
    r2 = run_fold(d2, y2, feats, 14.0, 2025)
    assert r1.chosen == r2.chosen
    assert np.allclose(r1.p, r2.p)
    assert max(r1.train_seasons) < 2025


def test_later_seasons_do_not_change_earlier_fold(table):
    feats = FEATURE_SETS["W3 + season context"]
    d = table.dropna(subset=feats)
    y = (d["N_target"] >= 14).astype(int).values
    keep = (d["season"] <= 2024).values
    r_all = run_fold(d, y, feats, 14.0, 2024)
    r_cut = run_fold(d[keep], y[keep], feats, 14.0, 2024)
    assert np.allclose(r_all.p, r_cut.p)


# --- policies -----------------------------------------------------------------

def test_nyc_rule_cases():
    d = pd.DataFrame({"F_prev": [96, 80, 80, 94], "F_target": [96, 96, 100, 96], "F_next": [80, 80, 80, 80]})
    assert list(nyc_rule(d)) == [1, 0, 1, 0]


def test_budget_cap_respected():
    p = np.array([.9, .8, .7, .6, .5, .9]); season = np.array([1, 1, 1, 1, 1, 2])
    a = budgeted_threshold(p, season, 0.55, k=2)
    assert list(a) == [1, 1, 0, 0, 0, 1]
    assert list(top_k(p, season, 2)) == [1, 1, 0, 0, 0, 1]
