"""CPU-compatible cashflow forecasting service and inference helpers."""
import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb

from predictive_ai.config import PROJECT_ROOT, load_yaml_config
from predictive_ai.data.preprocessing import TARGET_COL
from predictive_ai.features.engineering import build_features
from predictive_ai.models.baseline import (
    METHOD_LAST_WEEK,
    METHOD_MEAN_4W,
    METHODS,
    STATUS_INSUFFICIENT_HISTORY,
    STATUS_OK,
    fit_baseline_forecaster,
    predict_baseline,
)
from predictive_ai.models.evaluation import evaluate_predictions
from predictive_ai.models.training import METADATA_FILE, XGBoostForecaster
from predictive_ai.simulation.monte_carlo import assign_scale_bins, simulate_cashflow_paths

DATASET_CURRENCY = "USD"
CONTRACT_VERSION = "0.1-proposed"
# Only the 7-day horizon has been backtested (artifacts/metrics/cashflow_baseline_*.csv).
VALIDATED_HORIZON_DAYS = 7


def _resolve(path: str | Path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else PROJECT_ROOT / path


def load_forecaster_for_cpu(model_path: str | Path) -> XGBoostForecaster:
    """Load a model directory written by `save_model_artifact`, configured for CPU inference.

    Raises if the stored feature order does not match the booster's feature names.
    """
    path = _resolve(model_path)
    meta = json.loads((path / METADATA_FILE).read_text(encoding="utf-8"))
    booster = xgb.Booster()
    booster.load_model(path / meta["model_file"])
    booster.set_param({"device": "cpu"})
    if list(booster.feature_names or []) != list(meta["feature_cols"]):
        raise ValueError("booster feature names do not match metadata feature_cols")
    return XGBoostForecaster(booster, list(meta["feature_cols"]), meta["target_col"], meta)


def forecast_cashflow(model: Any, features_df: pd.DataFrame) -> pd.DataFrame:
    """Predict net cashflow for `account_id`/`date` rows with a fitted baseline model."""
    out = features_df[["account_id", "date"]].copy()
    out["forecast"] = predict_baseline(model, features_df)
    return out


def backtest_cashflow_baseline(
    daily: pd.DataFrame,
    horizon_days: int = 7,
    n_windows: int = 8,
    min_history_days: int = 28,
    mean_weeks: int = 4,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """Rolling-origin backtest of the seasonal baselines on the last `n_windows` weeks.

    `daily` has `account_id`, `date`, `net_cashflow`. Returns a per-window metrics table and
    per-method account-day predictions (`window`, `account_id`, `date`, `actual`, `forecast`).
    """
    last = daily["date"].max()
    first_start = last - pd.Timedelta(days=horizon_days * n_windows - 1)
    metrics, preds = [], {m: [] for m in METHODS}
    for w in range(n_windows):
        origin = first_start + pd.Timedelta(days=horizon_days * w)
        days = pd.date_range(origin, periods=horizon_days)
        for method in METHODS:
            model = fit_baseline_forecaster(
                daily, "net_cashflow", method, origin, min_history_days, mean_weeks, horizon_days
            )
            ids = model.eligible_accounts()
            grid = pd.MultiIndex.from_product([ids, days], names=["account_id", "date"])
            grid = grid.to_frame(index=False)
            actual = daily[(daily["date"].isin(days)) & daily["account_id"].isin(ids)]
            grid = grid.merge(actual, on=["account_id", "date"], how="left")
            grid["actual"] = grid.pop("net_cashflow").fillna(0.0)
            grid["forecast"] = forecast_cashflow(model, grid)["forecast"].to_numpy()
            grid.insert(0, "window", w + 1)
            preds[method].append(grid)
            week = grid.groupby("account_id")[["actual", "forecast"]].sum()
            day_m = evaluate_predictions(grid["actual"], grid["forecast"])
            wk_m = evaluate_predictions(week["actual"], week["forecast"])
            metrics.append(
                {
                    "window": w + 1,
                    "start": origin.date().isoformat(),
                    "end": days[-1].date().isoformat(),
                    "method": method,
                    "n_accounts": len(ids),
                    "mae_daily_usd": day_m["mae"],
                    "mae_7d_total_usd": wk_m["mae"],
                }
            )
    return pd.DataFrame(metrics), {m: pd.concat(p, ignore_index=True) for m, p in preds.items()}


def summarize_backtest(preds: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Pooled MAE over all windows (account-days and account-weeks) for each method."""
    rows = []
    for method, df in preds.items():
        week = df.groupby(["window", "account_id"])[["actual", "forecast"]].sum()
        rows.append(
            {
                "method": method,
                "n_account_weeks": len(week),
                "mae_daily_usd": evaluate_predictions(df["actual"], df["forecast"])["mae"],
                "mae_7d_total_usd": evaluate_predictions(week["actual"], week["forecast"])["mae"],
            }
        )
    return pd.DataFrame(rows)


def _money(value: float) -> float:
    return round(float(value), 2)


def forecast_balance_projection(
    daily: pd.DataFrame,
    account_id: str,
    as_of_date: str | pd.Timestamp,
    confirmed_current_balance: float,
    purchase_amount: float,
    purchase_date: str | pd.Timestamp,
    currency: str = DATASET_CURRENCY,
    horizon_days: int = VALIDATED_HORIZON_DAYS,
    method: str = METHOD_MEAN_4W,
    min_history_days: int = 28,
    mean_weeks: int = 4,
) -> dict[str, Any]:
    """Project daily balances with and without one purchase (contract in docs/foundation_fixes.md).

    `confirmed_current_balance` is the caller-confirmed closing balance of `as_of_date`; it is
    never derived from `balance_after_transaction`. Only `daily` rows up to `as_of_date` are
    used. Forecast days are `as_of_date + 1 .. as_of_date + horizon_days`; the purchase is
    debited once, at the start of `purchase_date`, which must be one of those days.
    """
    if currency != DATASET_CURRENCY:
        raise ValueError(f"Unsupported currency {currency!r}; dataset currency is USD")
    balance = float(confirmed_current_balance)
    amount = float(purchase_amount)
    if not np.isfinite(balance):
        raise ValueError("confirmed_current_balance must be finite")
    if not np.isfinite(amount) or amount <= 0:
        raise ValueError("purchase_amount must be a positive finite USD amount")
    as_of = pd.Timestamp(as_of_date).normalize()
    pay_day = pd.Timestamp(purchase_date).normalize()
    origin = as_of + pd.Timedelta(days=1)
    days = pd.date_range(origin, periods=horizon_days)
    if pay_day not in days:
        raise ValueError("purchase_date must fall within the forecast horizon after as_of_date")
    history = daily[daily["account_id"] == account_id]
    model = fit_baseline_forecaster(
        history, "net_cashflow", method, origin, min_history_days, mean_weeks, horizon_days
    )
    observed = int(model.observed_history_days([account_id])[0])
    result: dict[str, Any] = {
        "contract_version": CONTRACT_VERSION,
        "status": STATUS_OK,
        "account_id": account_id,
        "currency": DATASET_CURRENCY,
        "as_of_date": as_of.date().isoformat(),
        "forecast_start_date": origin.date().isoformat(),
        "horizon_days": horizon_days,
        "horizon_validated": horizon_days == VALIDATED_HORIZON_DAYS,
        "method": method,
        "observed_history_days": observed,
        "required_history_days": model.required_history_days,
        "confirmed_current_balance": _money(balance),
        "purchase_amount": _money(amount),
        "purchase_date": pay_day.date().isoformat(),
        "daily": [],
        "balance_at_purchase_before": None,
        "balance_at_purchase_after": None,
        "end_balance_before_purchase": None,
        "end_balance_after_purchase": None,
        "min_balance_after_purchase": None,
    }
    if observed < model.required_history_days:
        result["status"] = STATUS_INSUFFICIENT_HISTORY
        return result
    grid = pd.DataFrame({"account_id": account_id, "date": days})
    flow = forecast_cashflow(model, grid)["forecast"].to_numpy()
    before = balance + np.cumsum(flow)
    paid = np.asarray(days >= pay_day)
    after = before - amount * paid
    k = int(np.argmax(paid))
    opening = balance if k == 0 else before[k - 1]
    result["daily"] = [
        {
            "date": d.date().isoformat(),
            "net_cashflow_forecast": _money(f),
            "projected_balance_before_purchase": _money(b),
            "projected_balance_after_purchase": _money(a),
        }
        for d, f, b, a in zip(days, flow, before, after, strict=True)
    ]
    result["balance_at_purchase_before"] = _money(opening)
    result["balance_at_purchase_after"] = _money(opening - amount)
    result["end_balance_before_purchase"] = _money(before[-1])
    result["end_balance_after_purchase"] = _money(after[-1])
    result["min_balance_after_purchase"] = _money(min(after[k:].min(), opening - amount))
    return result


# ---------------------------------------------------------------- payment risk (contract 0.2)

METHOD_XGBOOST = "xgboost"
FORECAST_METHODS = (METHOD_XGBOOST, METHOD_MEAN_4W, METHOD_LAST_WEEK)
RISK_CONTRACT_VERSION = "0.2-proposed"
STATUS_BALANCE_UNAVAILABLE = "balance_unavailable"
BALANCE_SOURCE_CALLER = "caller"
BALANCE_SOURCE_DATASET = "dataset_reconciled_eod"
PAYMENT_TIMING = "debited_once_after_close_of_as_of_date_before_first_forecast_day"
PAYMENT_TIMING_DEFERRED = "debited_once_at_start_of_payment_date_before_its_cashflow"
RESIDUAL_POOL_FILE = "residual_pool.parquet"
RESIDUAL_COLUMNS = [f"r_{h}" for h in range(1, VALIDATED_HORIZON_DAYS + 1)]


@dataclass
class RiskContext:
    """Data and artifacts used by `assess_payment_risk`; load once and reuse.

    `panel` is the `preprocess_transactions` output, `balances` the `build_daily_balances`
    output (or None), `serving` the `metadata["serving"]` block of the model artifact.
    """

    panel: pd.DataFrame
    balances: pd.DataFrame | None
    model: XGBoostForecaster | None
    residual_pool: pd.DataFrame
    serving: dict[str, Any]
    n_simulations: int = 1000
    seed: int = 42
    quantiles: tuple[float, ...] = (0.05, 0.5, 0.95)
    min_history_days: int = 28
    mean_weeks: int = 4
    _by_account: dict[str, pd.DataFrame] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        pool = self.residual_pool.copy()
        pool["scale_bin"] = -1
        for method, edges in self.serving["scale_bin_edges"].items():
            rows = pool["method"] == method
            pool.loc[rows, "scale_bin"] = assign_scale_bins(pool.loc[rows, "scale"], edges)
        self.residual_pool = pool

    def account_panel(self, account_id: str) -> pd.DataFrame:
        """Daily panel rows of one account (cached)."""
        if account_id not in self._by_account:
            rows = self.panel[self.panel["account_id"] == account_id]
            if rows.empty:
                return rows
            self._by_account[account_id] = rows.reset_index(drop=True)
        return self._by_account[account_id]


def load_risk_context(
    model_dir: str | Path | None = None,
    panel_path: str | Path | None = None,
    balances_path: str | Path | None = None,
) -> RiskContext:
    """Load panel, balances, CPU model and residual pool (defaults from configs/*.yaml)."""
    paths = load_yaml_config("configs/project.yaml")["paths"]
    cfg = load_yaml_config("configs/model.yaml")
    model_dir = _resolve(model_dir or paths["cashflow_model_dir"])
    model = load_forecaster_for_cpu(model_dir)
    panel = pd.read_parquet(_resolve(panel_path or paths["daily_cashflow"]))
    bal_path = _resolve(balances_path or paths["daily_balances"])
    balances = pd.read_parquet(bal_path) if bal_path.is_file() else None
    risk = cfg["risk"]
    return RiskContext(
        panel=panel,
        balances=balances,
        model=model,
        residual_pool=pd.read_parquet(model_dir / RESIDUAL_POOL_FILE),
        serving=model.metadata["serving"],
        n_simulations=int(risk["n_simulations"]),
        seed=int(risk["seed"]),
        quantiles=tuple(float(q) for q in risk["quantiles"]),
        min_history_days=int(cfg["features"]["min_history_days"]),
        mean_weeks=int(cfg["cashflow_baseline"]["mean_weeks"]),
    )


@lru_cache(maxsize=1)
def default_risk_context() -> RiskContext:
    """Process-wide `RiskContext` from the default configured paths."""
    return load_risk_context()


def _forecast_account(
    ctx: RiskContext, account_id: str, as_of: pd.Timestamp, method: str
) -> tuple[np.ndarray | None, dict[str, Any]]:
    """7 daily forecasts for D+1..D+7 from history up to D only, or None with a reason."""
    origin = as_of + pd.Timedelta(days=1)
    hist = ctx.account_panel(account_id)
    hist = hist[hist["date"] <= as_of]  # nothing after the as-of day reaches the model
    info: dict[str, Any] = {"observed_history_days": 0, "scale": None}
    if hist.empty:
        info["reason"] = {
            "code": "no_transaction_history",
            "message": "No transactions on or before as_of_date for this account.",
        }
        return None, info
    observed = int((origin - hist["date"].min()).days)
    info["observed_history_days"] = observed
    if observed < ctx.min_history_days:
        info["reason"] = {
            "code": "insufficient_history",
            "message": f"{observed} observed days before the forecast start; "
            f"{ctx.min_history_days} required.",
        }
        return None, info
    feats = build_features(
        hist, [origin], horizon_days=VALIDATED_HORIZON_DAYS,
        min_history_days=ctx.min_history_days,
    )
    info["scale"] = float(feats["rolling_std_28"].iloc[0])
    if method == METHOD_XGBOOST:
        flow = ctx.model.predict(feats)
    else:
        base = fit_baseline_forecaster(
            hist.rename(columns={TARGET_COL: "net_cashflow"}), "net_cashflow", method, origin,
            ctx.min_history_days, ctx.mean_weeks, VALIDATED_HORIZON_DAYS,
        )
        grid = pd.DataFrame({"account_id": account_id, "date": feats["target_date"]})
        flow = predict_baseline(base, grid).to_numpy()
    return np.asarray(flow, dtype=float), info


def _quantile_key(q: float) -> str:
    return f"p{int(round(q * 100)):02d}"


def _scenario_json(summary: dict[str, Any], quantiles: tuple[float, ...]) -> dict[str, Any]:
    out = {
        "balance_after_decision_usd": _money(summary["balance_after_decision"]),
        "negative_immediately_after_decision": summary["negative_immediately_after_decision"],
        "balance_at_payment_time_usd": _money(summary["point_balance_at_payment_time"]),
        "negative_at_payment_time": summary["point_negative_at_payment_time"],
        "prob_negative_at_payment_time": round(summary["prob_negative_at_payment_time"], 4),
        "projected_eod_balance_usd": [_money(v) for v in summary["point_eod_balance"]],
        "projected_any_eod_negative": summary["point_any_eod_negative"],
        "prob_any_eod_negative_7d": round(summary["prob_any_eod_negative"], 4),
    }
    for q in quantiles:
        key = _quantile_key(q)
        out[f"eod_balance_{key}_usd"] = [
            _money(v) for v in summary["eod_balance_quantiles"][q]
        ]
    for q in quantiles:
        key = _quantile_key(q)
        out[f"min_eod_balance_7d_{key}_usd"] = _money(summary["min_eod_balance_quantiles"][q])
    return out


def assess_payment_risk(
    account_id: str,
    as_of_date: str | pd.Timestamp,
    payment_amount: float,
    current_balance: float | None = None,
    *,
    context: RiskContext | None = None,
    method: str | None = None,
    n_simulations: int | None = None,
    seed: int | None = None,
    payment_date: str | pd.Timestamp | None = None,
) -> dict[str, Any]:
    """Forecast 7 days of net cashflow and the shortfall risk of one hypothetical payment.

    Standing at the close of `as_of_date` (D), forecasts D+1..D+7 from history up to D, then
    projects end-of-day balances without and with `payment_amount` (USD, debited once; it
    must not already be part of the expected cashflow). By default the payment is debited
    right after D, before D+1 cashflow. `payment_date` (D+1..D+7) defers it to the start of
    that day, before that day's cashflow; both scenarios keep the same simulated paths.
    `current_balance` is the caller-confirmed balance at the close of D. When omitted, the
    dataset end-of-day balance of D is used only if it reconciles with signed amounts;
    otherwise status is `balance_unavailable` and the forecast is still returned.

    Returns a JSON-serializable dict (no NaN). Invalid requests raise `ValueError`; data
    limitations are reported through `status` and `reasons`. Contract: docs/ai1-handoff.md.
    """
    ctx = context or default_risk_context()
    use_selected_method = method is None
    method = ctx.serving["default_method"] if use_selected_method else method
    n_sims = ctx.n_simulations if n_simulations is None else n_simulations
    if not isinstance(n_sims, (int, np.integer)) or n_sims < 1:
        raise ValueError("n_simulations must be a positive integer")
    n_sims = int(n_sims)
    if method not in FORECAST_METHODS:
        raise ValueError(f"Unknown method {method!r}; expected one of {FORECAST_METHODS}")
    if method == METHOD_XGBOOST and ctx.model is None:
        raise ValueError("method 'xgboost' needs a loaded model")
    amount = float(payment_amount)
    if not np.isfinite(amount) or amount < 0:
        raise ValueError("payment_amount must be a finite USD amount >= 0")
    if current_balance is not None and not np.isfinite(float(current_balance)):
        raise ValueError("current_balance must be finite when provided")
    as_of = pd.Timestamp(as_of_date)
    if as_of != as_of.normalize():
        raise ValueError("as_of_date must be a calendar day")
    last_day = ctx.panel["date"].max()
    if as_of > last_day:
        raise ValueError(f"as_of_date is after the last observed day {last_day.date()}")
    days = pd.date_range(as_of + pd.Timedelta(days=1), periods=VALIDATED_HORIZON_DAYS)
    pay_day = days[0] if payment_date is None else pd.Timestamp(payment_date)
    if pay_day != pay_day.normalize() or pay_day not in days:
        raise ValueError(
            f"payment_date must be a calendar day from {days[0].date()} to {days[-1].date()}"
        )
    pay_index = int(days.get_loc(pay_day))
    serving = ctx.serving
    # Older artifacts selected the winner and stopping round on the residual-pool weeks.
    selection_end = pd.Timestamp(serving.get("selection_target_end", serving["residual_pool_end"]))
    model_ready = as_of >= max(selection_end, pd.Timestamp(serving["train_target_end"]))
    forecast_ready = model_ready if method == METHOD_XGBOOST else (
        not use_selected_method or as_of >= selection_end
    )
    pool_ready = as_of >= pd.Timestamp(serving["residual_pool_end"])
    result: dict[str, Any] = {
        "contract_version": RISK_CONTRACT_VERSION,
        "status": STATUS_OK,
        "reasons": [],
        "account_id": account_id,
        "currency": DATASET_CURRENCY,
        "as_of_date": as_of.date().isoformat(),
        "forecast_dates": [d.date().isoformat() for d in days],
        "payment": {
            "amount_usd": _money(amount),
            "timing": PAYMENT_TIMING if pay_index == 0 else PAYMENT_TIMING_DEFERRED,
            "date": pay_day.date().isoformat(),
            "days_observed_from_payment_date": VALIDATED_HORIZON_DAYS - pay_index,
        },
        "forecast": None,
        "opening_balance": {"value_usd": None, "source": None, "negative": None},
        "scenarios": None,
        "risk_change": None,
        "simulation": None,
        "evaluation_flags": {
            "horizon_validated": True,
            "as_of_weekday_evaluated": bool(as_of.day_of_week == 6),
            "forecast_out_of_sample": forecast_ready,
            "risk_residuals_precede_as_of": pool_ready,
        },
    }
    if not forecast_ready:
        result["status"] = "artifact_unavailable"
        result["reasons"].append({
            "code": "forecast_not_available_as_of",
            "message": "Training or method selection used outcomes after as_of_date.",
        })
        return result
    flow, info = _forecast_account(ctx, account_id, as_of, method)
    if flow is None:
        result["status"] = STATUS_INSUFFICIENT_HISTORY
        result["reasons"].append(info["reason"])
        result["forecast"] = {
            "method": method,
            "observed_history_days": info["observed_history_days"],
            "required_history_days": ctx.min_history_days,
        }
        return result
    daily = [_money(v) for v in flow]
    result["forecast"] = {
        "method": method,
        "daily_net_cashflow_usd": daily,
        "total_7d_net_cashflow_usd": _money(sum(daily)),
        "observed_history_days": info["observed_history_days"],
        "required_history_days": ctx.min_history_days,
    }

    if current_balance is not None:
        opening, source = float(current_balance), BALANCE_SOURCE_CALLER
    else:
        opening, source, reason = _dataset_balance(ctx, account_id, as_of)
        if opening is None:
            result["status"] = STATUS_BALANCE_UNAVAILABLE
            result["reasons"].append(reason)
            return result
    result["opening_balance"] = {
        "value_usd": _money(opening),
        "source": source,
        "negative": bool(_money(opening) < 0),
    }

    if not pool_ready:
        result["status"] = "artifact_unavailable"
        result["reasons"].append({
            "code": "calibration_not_available_as_of",
            "message": "The residual pool used outcomes after as_of_date.",
        })
        return result
    pool = ctx.residual_pool[ctx.residual_pool["method"] == method]
    stratum = int(assign_scale_bins([info["scale"]], serving["scale_bin_edges"][method])[0])
    vectors = pool.loc[pool["scale_bin"] == stratum, RESIDUAL_COLUMNS].to_numpy()
    if len(vectors) == 0:
        stratum, vectors = -1, pool[RESIDUAL_COLUMNS].to_numpy()
    sim_seed = int(ctx.seed if seed is None else seed)
    sim = simulate_cashflow_paths(
        np.asarray(daily), 1.0, _money(opening), amount, n_sims, sim_seed, vectors,
        ctx.quantiles, payment_day_index=pay_index,
    )
    result["scenarios"] = {
        "no_payment": _scenario_json(sim["no_payment"], ctx.quantiles),
        "with_payment": _scenario_json(sim["with_payment"], ctx.quantiles),
    }
    result["risk_change"] = {
        "prob_any_eod_negative_7d_increase_pp": round(
            100 * sim["prob_any_eod_negative_increase"], 2
        ),
    }
    result["simulation"] = {
        "n_simulations": n_sims,
        "seed": sim_seed,
        "sampling": "same resampled 7-day residual vectors for both scenarios",
        "residual_source": serving["residual_source"],
        "residual_pool_start": serving["residual_pool_start"],
        "residual_pool_end": serving["residual_pool_end"],
        "scale_feature": "rolling_std_28",
        "scale_value_usd": _money(info["scale"]),
        "scale_stratum": stratum,
        "n_residual_vectors_in_stratum": int(len(vectors)),
        "event": "end-of-day balance < 0 USD on at least one of the 7 forecast days",
    }
    return result


def _dataset_balance(
    ctx: RiskContext, account_id: str, as_of: pd.Timestamp
) -> tuple[float | None, str | None, dict[str, str] | None]:
    """Reconciled dataset end-of-day balance of D, or None with a reason."""
    if ctx.balances is None:
        return None, None, {
            "code": "no_balance_table",
            "message": "No caller balance and no daily balance table is loaded.",
        }
    row = ctx.balances[(ctx.balances["account_id"] == account_id)
                       & (ctx.balances["date"] == as_of)]
    if row.empty:
        return None, None, {
            "code": "no_balance_record",
            "message": "No dataset balance for this account on as_of_date.",
        }
    if not bool(row["balance_reconciled"].iloc[0]):
        return None, None, {
            "code": "balance_not_reconciled",
            "message": "Recorded end-of-day balance does not match initial balance plus "
            "signed amounts (fee rows without balance effect or out-of-order posting). "
            "Pass a confirmed current_balance.",
        }
    return float(row["recorded_eod_balance"].iloc[0]), BALANCE_SOURCE_DATASET, None


__all__ = [
    "RiskContext",
    "assess_payment_risk",
    "backtest_cashflow_baseline",
    "default_risk_context",
    "forecast_balance_projection",
    "forecast_cashflow",
    "load_forecaster_for_cpu",
    "load_risk_context",
    "summarize_backtest",
]
