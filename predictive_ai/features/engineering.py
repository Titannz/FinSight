"""Feature engineering transformations for cashflow and risk modeling.

Direct multi-horizon design: one row per (account, origin O, horizon h). The target date is
T = O + h - 1. Every feature is fixed at O from the account's history strictly before O, so
no actual value on or after O (and no recursive prediction) enters any horizon:

- calendar features describe T (known in advance);
- `lag_1` is the last observed day, O - 1, for every h;
- `lag_7`, `lag_14`, `lag_28` are T - k (same weekday as T); valid only when k >= horizon;
- rolling mean/std cover the w days O - w .. O - 1 (std uses ddof=1).

Days before an account's first transaction are missing (NaN), never zero.
"""
from collections.abc import Iterable

import numpy as np
import pandas as pd

from predictive_ai.data.preprocessing import TARGET_COL

ORIGIN_LAGS = (1,)
TARGET_LAGS = (7, 14, 28)
MEAN_WINDOWS = (7, 14, 28)
STD_WINDOWS = (7, 28)
CALENDAR_COLUMNS = ["day_of_week", "day_of_month", "is_weekend"]
FEATURE_COLUMNS = (
    CALENDAR_COLUMNS
    + [f"lag_{k}" for k in (*ORIGIN_LAGS, *TARGET_LAGS)]
    + [f"rolling_mean_{w}" for w in MEAN_WINDOWS]
    + [f"rolling_std_{w}" for w in STD_WINDOWS]
)
KEY_COLUMNS = ["account_id", "origin", "horizon", "target_date"]
OUTPUT_COLUMNS = KEY_COLUMNS + ["history_days"] + FEATURE_COLUMNS + [TARGET_COL]


def _validate_panel(df: pd.DataFrame) -> None:
    missing = {"account_id", "date", TARGET_COL} - set(df.columns)
    if missing:
        raise ValueError(f"panel missing columns: {sorted(missing)}")
    if not pd.api.types.is_datetime64_any_dtype(df["date"]):
        raise TypeError("`date` must be datetime64")
    if df["date"].isna().any() or not (df["date"] == df["date"].dt.normalize()).all():
        raise ValueError("`date` must be calendar days without missing values")
    if df.duplicated(["account_id", "date"]).any():
        raise ValueError("panel has duplicate account_id/date rows")
    if not np.isfinite(df[TARGET_COL].to_numpy(dtype=float)).all():
        raise ValueError(f"`{TARGET_COL}` contains non-finite values")
    span = df.groupby("account_id")["date"].agg(["min", "max", "size"])
    if ((span["max"] - span["min"]).dt.days + 1 != span["size"]).any():
        raise ValueError("panel has gaps; build it with preprocess_transactions")


def default_origins(
    df: pd.DataFrame, horizon_days: int = 7, min_history_days: int = 28, step_days: int = 7
) -> pd.DatetimeIndex:
    """Origins every `step_days`, the last window ending on the last panel date.

    The earliest origin leaves `min_history_days` of global history. With the defaults the
    grid contains the origins of the existing 8-window baseline backtest.
    """
    start, end = df["date"].min(), df["date"].max()
    last = end - pd.Timedelta(days=horizon_days - 1)
    earliest = start + pd.Timedelta(days=min_history_days)
    if last < earliest:
        return pd.DatetimeIndex([])
    n = (last - earliest).days // step_days + 1
    return pd.date_range(end=last, periods=n, freq=f"{step_days}D")


def build_features(
    df: pd.DataFrame,
    origins: Iterable[pd.Timestamp] | None = None,
    horizon_days: int = 7,
    min_history_days: int = 28,
    drop_insufficient: bool = True,
    origin_step_days: int = 7,
) -> pd.DataFrame:
    """Create calendar, lag and rolling features from a daily panel (`OUTPUT_COLUMNS`).

    `df` is the output of `preprocess_transactions`; only `account_id`, `date` and
    `daily_net_cashflow` are read. By default only accounts with at least
    `min_history_days` observed days before the origin are kept (same cohort as the
    baseline); with `drop_insufficient=False` accounts with any history are kept and features
    that would need days before the first transaction are NaN. The target is NaN when T is
    beyond the panel.
    """
    if horizon_days < 1:
        raise ValueError("horizon_days must be >= 1")
    if min(TARGET_LAGS) < horizon_days:
        raise ValueError("target-anchored lags would read days on/after the origin")
    _validate_panel(df)
    if origins is None:
        origins = default_origins(df, horizon_days, min_history_days, origin_step_days)
    origins = pd.DatetimeIndex(origins)
    if len(origins) and not (origins == origins.normalize()).all():
        raise ValueError("origins must be calendar days")

    start, end = df["date"].min(), df["date"].max()
    n_days = (end - start).days + 1
    ids = pd.Index(np.sort(df["account_id"].unique()))
    rows = ids.get_indexer(df["account_id"])
    cols = (df["date"] - start).dt.days.to_numpy()
    values = np.full((len(ids), n_days), np.nan)
    values[rows, cols] = df[TARGET_COL].to_numpy(dtype=float)
    first_col = np.full(len(ids), n_days)
    np.minimum.at(first_col, rows, cols)

    chunks = []
    for origin in origins:
        o = (origin - start).days
        if o > n_days:
            raise ValueError(f"origin {origin.date()} leaves unobserved days after {end.date()}")
        history = np.clip(o - first_col, 0, None)
        keep = history >= min_history_days if drop_insufficient else history > 0
        sel = np.flatnonzero(keep)
        if not len(sel):
            continue
        y = values[sel]
        fixed = {f"lag_{k}": _column(y, o - k) for k in ORIGIN_LAGS}
        for w in MEAN_WINDOWS:
            fixed[f"rolling_mean_{w}"] = _window(y, o, w).mean(axis=1)
        for w in STD_WINDOWS:
            fixed[f"rolling_std_{w}"] = _window(y, o, w).std(axis=1, ddof=1)
        for h in range(1, horizon_days + 1):
            t = o + h - 1
            target_date = origin + pd.Timedelta(days=h - 1)
            n = len(sel)
            chunk = {
                "account_id": ids[sel],
                "origin": np.full(n, origin.to_datetime64()),
                "horizon": np.full(n, h, dtype=np.int8),
                "target_date": np.full(n, target_date.to_datetime64()),
                "history_days": history[sel].astype(np.int32),
                "day_of_week": np.full(n, target_date.day_of_week, dtype=np.int8),
                "day_of_month": np.full(n, target_date.day, dtype=np.int8),
                "is_weekend": np.full(n, int(target_date.day_of_week >= 5), dtype=np.int8),
                **fixed,
            }
            for k in TARGET_LAGS:
                chunk[f"lag_{k}"] = _column(y, t - k)
            chunk[TARGET_COL] = _column(y, t)
            chunks.append(pd.DataFrame(chunk))
    if not chunks:
        return pd.DataFrame(columns=OUTPUT_COLUMNS)
    out = pd.concat(chunks, ignore_index=True)[OUTPUT_COLUMNS]
    return out.sort_values(["origin", "account_id", "horizon"], ignore_index=True)


def _column(y: np.ndarray, c: int) -> np.ndarray:
    """Column `c` of the dense history, NaN outside it (never wraps around)."""
    if 0 <= c < y.shape[1]:
        return y[:, c].copy()
    return np.full(y.shape[0], np.nan)


def _window(y: np.ndarray, o: int, w: int) -> np.ndarray:
    """Days o - w .. o - 1, all NaN if they start before the panel."""
    if o - w < 0:
        return np.full((y.shape[0], w), np.nan)
    return y[:, o - w : o]
