"""Baseline forecasting models for benchmark comparison."""
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np
import pandas as pd

# Single definition of the signed daily sum, re-exported for existing callers.
from predictive_ai.data.preprocessing import aggregate_daily_cashflow  # noqa: F401

METHOD_MEAN_4W = "mean_4_same_weekday"
METHOD_LAST_WEEK = "last_week_same_weekday"
METHODS = (METHOD_MEAN_4W, METHOD_LAST_WEEK)

STATUS_OK = "ok"
STATUS_INSUFFICIENT_HISTORY = "insufficient_history"

SEASON_DAYS = 7


class InsufficientHistoryError(ValueError):
    """Raised when accounts lack the observed history a baseline forecast needs."""

    def __init__(self, account_ids: Iterable[str], required_days: int) -> None:
        self.account_ids = sorted(set(account_ids))
        self.required_days = required_days
        shown = ", ".join(map(str, self.account_ids[:5]))
        super().__init__(
            f"{STATUS_INSUFFICIENT_HISTORY}: {len(self.account_ids)} account(s) have fewer than "
            f"{required_days} observed days before the origin ({shown})"
        )


@dataclass
class SeasonalBaseline:
    """Dense zero-filled daily history per account, observed strictly before `origin`."""

    method: str
    origin: pd.Timestamp
    start: pd.Timestamp
    account_ids: pd.Index
    history: np.ndarray  # (accounts, days) from `start` to origin - 1 day
    first_day: np.ndarray  # day index of each account's first transaction
    min_history_days: int
    mean_weeks: int
    horizon_days: int = 7

    @property
    def lag_weeks(self) -> int:
        """Number of past same-weekday values averaged by the method."""
        return 1 if self.method == METHOD_LAST_WEEK else self.mean_weeks

    @property
    def required_history_days(self) -> int:
        """Observed days needed: the cohort rule, and never less than the lag look-back."""
        return max(self.min_history_days, SEASON_DAYS * self.lag_weeks)

    def observed_history_days(self, account_ids: Iterable[str]) -> np.ndarray:
        """Days from each account's first entry to `origin - 1`, inclusive; 0 if unseen."""
        rows = self.account_ids.get_indexer(pd.Index(list(account_ids)))
        n_days = self.history.shape[1]
        days = np.zeros(len(rows), dtype=int)
        seen = rows >= 0
        days[seen] = n_days - self.first_day[rows[seen]]
        return days

    def eligible_accounts(self) -> pd.Index:
        """Accounts whose first entry is at least `required_history_days` before `origin`."""
        days = self.observed_history_days(self.account_ids)
        return self.account_ids[days >= self.required_history_days]


def _validate_daily(train_df: pd.DataFrame, target_col: str) -> None:
    missing = {"account_id", "date", target_col} - set(train_df.columns)
    if missing:
        raise ValueError(f"train_df is missing columns: {sorted(missing)}")
    dates = train_df["date"]
    if not pd.api.types.is_datetime64_any_dtype(dates):
        raise TypeError("`date` must be a datetime64 column")
    if dates.isna().any():
        raise ValueError("`date` contains missing values")
    if not (dates == dates.dt.normalize()).all():
        raise ValueError("`date` must be calendar days (midnight timestamps)")
    if not np.isfinite(train_df[target_col].to_numpy(dtype=float)).all():
        raise ValueError(f"`{target_col}` contains non-finite values")


def fit_baseline_forecaster(
    train_df: pd.DataFrame,
    target_col: str,
    method: str = METHOD_MEAN_4W,
    origin: pd.Timestamp | None = None,
    min_history_days: int = 28,
    mean_weeks: int = 4,
    horizon_days: int = 7,
) -> SeasonalBaseline:
    """Build the history for a seasonal-naive forecaster.

    `train_df` has `account_id`, `date` and `target_col`. Rows on or after `origin` are
    ignored; row order does not matter. `origin` is the first forecast day (default: day
    after the last date). With no rows before `origin` the model has no eligible account.
    """
    if method not in METHODS:
        raise ValueError(f"Unknown method: {method}")
    if horizon_days < 1 or mean_weeks < 1 or min_history_days < 0:
        raise ValueError("horizon_days and mean_weeks must be >= 1, min_history_days >= 0")
    _validate_daily(train_df, target_col)
    if origin is None:
        origin = train_df["date"].max() + pd.Timedelta(days=1)
    origin = pd.Timestamp(origin)
    if origin != origin.normalize():
        raise ValueError("origin must be a calendar day (midnight timestamp)")
    df = train_df[train_df["date"] < origin]
    start = df["date"].min() if len(df) else origin
    n_days = (origin - start).days
    ids = pd.Index(np.sort(df["account_id"].unique()))
    history = np.zeros((len(ids), n_days))
    rows = ids.get_indexer(df["account_id"])
    cols = (df["date"] - start).dt.days.to_numpy()
    np.add.at(history, (rows, cols), df[target_col].to_numpy(dtype=float))
    first = df.groupby("account_id")["date"].min().reindex(ids)
    first_day = (first - start).dt.days.to_numpy(dtype=int)
    return SeasonalBaseline(
        method, origin, start, ids, history, first_day, min_history_days, mean_weeks,
        horizon_days,
    )


def predict_baseline(model: SeasonalBaseline, horizon_df: pd.DataFrame) -> pd.Series:
    """Forecast each `account_id`/`date` row within `model.horizon_days` of the origin.

    Step `s` (0-based) uses the same weekday from the latest observed week(s) before the
    origin, so the look-back never exceeds `7 * lag_weeks` days for any horizon. Raises
    `InsufficientHistoryError` for accounts below `required_history_days`, unseen ones included.
    """
    dates = horizon_df["date"]
    offset = (dates - model.origin).dt.days.to_numpy()
    if ((offset < 0) | (offset >= model.horizon_days)).any():
        raise ValueError(f"horizon dates must fall in the {model.horizon_days} days from origin")
    days = model.observed_history_days(horizon_df["account_id"])
    short = days < model.required_history_days
    if short.any():
        bad = horizon_df["account_id"].to_numpy()[short]
        raise InsufficientHistoryError(bad, model.required_history_days)
    rows = model.account_ids.get_indexer(horizon_df["account_id"])
    n_days = model.history.shape[1]
    base = n_days + offset - SEASON_DAYS * (offset // SEASON_DAYS + 1)
    idx = np.stack([base - SEASON_DAYS * k for k in range(model.lag_weeks)])
    if (idx < 0).any() or (idx >= n_days).any():  # guarded by eligibility; never wrap around
        raise RuntimeError("look-back index outside observed history")
    lags = model.history[rows, idx]
    return pd.Series(lags.mean(axis=0), index=horizon_df.index, name="forecast")
