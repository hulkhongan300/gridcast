"""Gradient-boosting model: training, backtest and forecast."""

import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from gridcast.features import FEATURES

BACKTEST_DAYS = 90


def fit(df: pd.DataFrame) -> HistGradientBoostingRegressor:
    known = df.dropna(subset=["mwh"])  # missing feature values are fine: the model handles NaN natively
    model = HistGradientBoostingRegressor(
        max_iter=500, learning_rate=0.05, categorical_features=["hour", "weekday"], random_state=0
    )
    return model.fit(known[FEATURES], known["mwh"])


def predict(model: HistGradientBoostingRegressor, rows: pd.DataFrame) -> pd.Series:
    return pd.Series(model.predict(rows[FEATURES]), index=rows.index, name="mwh")


def backtest(df: pd.DataFrame, days: int = BACKTEST_DAYS) -> pd.Series:
    """Predicts the last ``days`` days with a model trained only on the data before them.

    Uses observed temperatures where a live forecast would use forecast temperatures,
    so it is slightly optimistic.
    """
    known = df.dropna(subset=["mwh"])
    split = known.index.max() - pd.Timedelta(days=days)
    model = fit(known[known.index <= split])
    return predict(model, known[known.index > split])
