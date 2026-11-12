"""Two-stage ("hurdle") water-requirement model.

The target is zero on most days and a large positive depth on irrigation days, so one
regressor trained with squared error hedges between the two. The hurdle model mirrors
the two questions the system has to answer:

    1. classifier  -> is irrigation required today?      P(need > 0)
    2. regressor   -> if so, how much?                   E[need | need > 0]   (trained on irrigation days)

    prediction = amount  if  P(need > 0) >= threshold  else 0

The probability doubles as the model's confidence in the yes/no decision.
"""
from __future__ import annotations

import numpy as np
from sklearn.base import BaseEstimator, RegressorMixin


class HurdleRegressor(BaseEstimator, RegressorMixin):
    def __init__(self, classifier=None, regressor=None, threshold: float = 0.5):
        self.classifier = classifier
        self.regressor = regressor
        self.threshold = threshold

    def fit(self, X, y):
        y = np.asarray(y, dtype=float)
        positive = y > 0
        self.classifier.fit(X, positive.astype(int))
        self.regressor.fit(X[positive], y[positive])
        return self

    def __sklearn_is_fitted__(self) -> bool:  # estimators may be fitted before being wrapped
        return self.classifier is not None and self.regressor is not None

    def predict_proba_required(self, X) -> np.ndarray:
        return np.asarray(self.classifier.predict_proba(X))[:, 1]

    def predict_amount(self, X) -> np.ndarray:
        return np.clip(np.asarray(self.regressor.predict(X), dtype=float), 0.0, None)

    def predict(self, X) -> np.ndarray:
        proba = self.predict_proba_required(X)
        return np.where(proba >= self.threshold, self.predict_amount(X), 0.0)
