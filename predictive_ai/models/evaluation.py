"""Offline evaluation metrics and diagnostic reporting for forecasting models."""
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd


def evaluate_predictions(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, float]:
    """Compute mean absolute error and the number of evaluated points."""
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    if y_true.shape != y_pred.shape:
        raise ValueError("y_true and y_pred must have the same shape")
    mae = float(np.abs(y_true - y_pred).mean()) if y_true.size else float("nan")
    return {"mae": mae, "n": float(y_true.size)}


SPLIT_TRAIN = "train"
SPLIT_VALIDATION = "validation"
SPLIT_HOLDOUT = "holdout"
SPLIT_UNUSED = "unused"


def make_split_plan(
    last_date: pd.Timestamp,
    horizon_days: int = 7,
    n_validation_windows: int = 4,
    n_holdout_windows: int = 4,
) -> dict[str, Any]:
    """Chronological plan: non-overlapping 7-day windows ending on `last_date`.

    The last `n_validation_windows + n_holdout_windows` windows are the existing baseline
    backtest windows. Validation (earlier) is for model and feature selection; holdout
    (latest) is scored once after the configuration is frozen. Training rows are those whose
    target date is before the first validation origin.
    """
    n = n_validation_windows + n_holdout_windows
    first = pd.Timestamp(last_date) - pd.Timedelta(days=horizon_days * n - 1)
    origins = [first + pd.Timedelta(days=horizon_days * k) for k in range(n)]
    return {
        "horizon_days": horizon_days,
        "train_target_end": first - pd.Timedelta(days=1),
        "validation_origins": origins[:n_validation_windows],
        "holdout_origins": origins[n_validation_windows:],
    }


def assign_split(features: pd.DataFrame, plan: dict[str, Any]) -> pd.Series:
    """Label rows train / validation / holdout / unused by origin and target date."""
    origin, target = features["origin"], features["target_date"]
    split = np.full(len(features), SPLIT_UNUSED, dtype=object)
    split[(target <= plan["train_target_end"]).to_numpy()] = SPLIT_TRAIN
    split[origin.isin(plan["validation_origins"]).to_numpy()] = SPLIT_VALIDATION
    split[origin.isin(plan["holdout_origins"]).to_numpy()] = SPLIT_HOLDOUT
    return pd.Series(split, index=features.index, name="split")


def rolling_backtest_folds(
    features: pd.DataFrame, eval_origins: list[pd.Timestamp]
) -> list[tuple[pd.Timestamp, np.ndarray, np.ndarray]]:
    """Expanding-window folds `(origin, train_mask, eval_mask)`.

    Training rows are those whose target is already known at the evaluation origin
    (`target_date < origin`); evaluation rows are all horizons of that origin. Features of
    both sides only use days before their own origin, so no fold sees its own actuals.
    """
    folds = []
    for origin in eval_origins:
        origin = pd.Timestamp(origin)
        train = (features["target_date"] < origin).to_numpy()
        evaluate = (features["origin"] == origin).to_numpy()
        folds.append((origin, train, evaluate))
    return folds


def summarize_weekly_errors(
    preds: pd.DataFrame, group_col: str = "origin", quantiles: tuple[float, ...] = (0.5, 0.9)
) -> pd.DataFrame:
    """MAE per account-day and of 7-day totals, per `group_col` value and pooled (`all`).

    `preds` has `account_id`, `origin`, `actual`, `forecast` (one row per account-day). The
    7-day error always sums forecast and actual per account and origin before taking |error|;
    `group_col` must be constant within each account-origin week.
    """
    if preds.empty:
        raise ValueError("preds must not be empty")
    keys = ["origin", "account_id"]
    week = preds.groupby(keys)[["actual", "forecast"]].sum()
    labels = preds.groupby(keys)[group_col]
    if group_col not in keys:
        if (labels.nunique() > 1).any():
            raise ValueError(f"`{group_col}` varies within an account-week")
        week[group_col] = labels.first()
    week = week.reset_index()
    week["abs_err"] = (week["actual"] - week["forecast"]).abs()
    day_err = (preds["actual"] - preds["forecast"]).abs()
    rows = []
    for key, idx in [*preds.groupby(group_col).groups.items(), ("all", preds.index)]:
        w = week if key == "all" else week[week[group_col] == key]
        row = {
            group_col: key,
            "n_account_weeks": len(w),
            "n_account_days": len(idx),
            "mae_daily_usd": float(day_err.loc[idx].mean()),
            "mae_7d_total_usd": float(w["abs_err"].mean()),
        }
        for q in quantiles:
            row[f"abs_err_7d_p{int(round(q * 100))}_usd"] = float(w["abs_err"].quantile(q))
        rows.append(row)
    return pd.DataFrame(rows)


def brier_score(prob: np.ndarray, outcome: np.ndarray) -> float:
    """Mean squared difference between probabilities in [0, 1] and 0/1 outcomes."""
    p = np.asarray(prob, dtype=float)
    o = np.asarray(outcome, dtype=float)
    if p.shape != o.shape or p.size == 0:
        raise ValueError("prob and outcome must be non-empty with the same shape")
    if ((p < 0) | (p > 1)).any() or not np.isin(o, (0.0, 1.0)).all():
        raise ValueError("prob must be in [0, 1] and outcome in {0, 1}")
    return float(np.mean((p - o) ** 2))


def save_evaluation_report(metrics: dict[str, Any], output_path: str) -> None:
    """Save computed evaluation metrics as JSON, creating parent directories.

    NaN and infinity are rejected (`allow_nan=False`) so the file is strict JSON.
    """
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(metrics, indent=2, ensure_ascii=False, allow_nan=False)
    path.write_text(text, encoding="utf-8")
