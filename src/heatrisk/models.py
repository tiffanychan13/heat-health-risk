"""Risk models: P(high-burden day | information at 8 a.m.).

Two model families, both fit on training seasons only:

* ``LogitModel``: L2-penalized logistic regression, in the notation of the
  final report,

      beta_hat(S, lam) = argmin_beta  -1/n sum_i [y_i log p_i + (1-y_i) log(1-p_i)]
                                      + lam * ||beta_slope||_2^2,
      p_i = sigmoid(beta_0 + beta_slope' x_{i,S}).

  scikit-learn minimises 0.5||w||^2 + C sum_i loss_i, which is the same
  problem with C = 1 / (2 n lam). Inputs are standardized with means and
  standard deviations from the training rows only.

* ``CountModel``: negative-binomial regression for the visit count N_s
  (log link, dispersion alpha by maximum likelihood). The probability of a
  high-burden day is P(N_s >= kappa) = 1 - F_NB(kappa - 1; mu, alpha).

ED counts enter as log(1 + count): the counts are heavily right-skewed
(median 2, maximum 156). The transform is fixed, not fitted, so it cannot leak.
"""

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

LAMBDAS = (1e-4, 1e-3, 1e-2, 1e-1)


def design(d: pd.DataFrame, features) -> np.ndarray:
    X = d[list(features)].astype(float).copy()
    for f in features:
        if f.startswith("N_"):
            X[f] = np.log1p(X[f])
    return X.values


class LogitModel:
    family = "logit"

    def __init__(self, features, lam: float):
        self.features, self.lam = list(features), lam

    @property
    def name(self):
        return f"logit(lam={self.lam:g})"

    def fit(self, d: pd.DataFrame, y):
        n = len(d)
        self.pipe = make_pipeline(
            StandardScaler(),
            LogisticRegression(C=1.0 / (2 * n * self.lam), max_iter=5000),
        ).fit(design(d, self.features), np.asarray(y))
        return self

    def predict_proba(self, d: pd.DataFrame) -> np.ndarray:
        return self.pipe.predict_proba(design(d, self.features))[:, 1]

    @property
    def coef(self) -> pd.Series:
        return pd.Series(self.pipe[-1].coef_[0], index=self.features)


class CountModel:
    """Negative-binomial regression on standardized inputs; kappa set at fit time."""
    family = "negbin"
    name = "negbin"

    def __init__(self, features, kappa: float):
        self.features, self.kappa = list(features), kappa

    def fit(self, d: pd.DataFrame, y=None):
        import statsmodels.api as sm
        X = design(d, self.features)
        self.mu_, self.sd_ = X.mean(0), X.std(0) + 1e-12
        Z = sm.add_constant((X - self.mu_) / self.sd_, has_constant="add")
        res = sm.NegativeBinomial(d["N_target"].values, Z).fit(disp=0, maxiter=500)
        self.params_ = res.params
        return self

    def predict_proba(self, d: pd.DataFrame) -> np.ndarray:
        X = (design(d, self.features) - self.mu_) / self.sd_
        beta, alpha = self.params_[:-1], self.params_[-1]
        mu = np.exp(beta[0] + X @ beta[1:])
        # statsmodels NB2: var = mu + alpha mu^2  ->  scipy nbinom(n=1/alpha, p=n/(n+mu))
        r = 1.0 / alpha
        return stats.nbinom.sf(np.ceil(self.kappa) - 1, r, r / (r + mu))


def candidates(features, kappa):
    """The model/hyperparameter grid searched inside each training history."""
    return [LogitModel(features, lam) for lam in LAMBDAS] + [CountModel(features, kappa)]
