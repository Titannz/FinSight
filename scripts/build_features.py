"""Build the daily cashflow panel and XGBoost features from data/raw/transactions.parquet.

Writes data/processed/daily_cashflow.parquet, data/features/cashflow_features.parquet,
data/processed/daily_balances.parquet and artifacts/metrics/feature_pipeline_report.json.
Reads raw data only; trains nothing. Balance columns feed only the balance table, never the
features.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.config import load_yaml_config  # noqa: E402
from predictive_ai.data.loader import load_reference_table, load_transactions  # noqa: E402
from predictive_ai.data.preprocessing import (  # noqa: E402
    TARGET_COL,
    build_daily_balances,
    preprocess_transactions,
)
from predictive_ai.features.engineering import (  # noqa: E402
    FEATURE_COLUMNS,
    build_features,
    default_origins,
)
from predictive_ai.forecasting.cashflow import backtest_cashflow_baseline  # noqa: E402
from predictive_ai.models.baseline import (  # noqa: E402
    METHOD_LAST_WEEK,
    aggregate_daily_cashflow,
)
from predictive_ai.models.evaluation import (  # noqa: E402
    assign_split,
    make_split_plan,
    save_evaluation_report,
)

# No balance field is read for the panel or features: they come from signed amounts only.
COLUMNS = ["transaction_id", "account_id", "timestamp", "amount", "currency", "transaction_type"]
# Read separately, in file row order, for the end-of-day balance table.
BALANCE_COLUMNS = ["account_id", "timestamp", "amount", "balance_after_transaction"]


def _iso(value: object) -> object:
    if isinstance(value, pd.Timestamp):
        return value.date().isoformat()
    if isinstance(value, list):
        return [_iso(v) for v in value]
    return value


def _rounded_stat(value: float, digits: int) -> float | None:
    """Represent an undefined group statistic as JSON null."""
    return None if pd.isna(value) else round(float(value), digits)


def main() -> None:
    """Run preprocessing and feature engineering, verify, save Parquet and a JSON report."""
    paths = load_yaml_config("configs/project.yaml")["paths"]
    cfg = load_yaml_config("configs/model.yaml")
    fcfg, scfg = cfg["features"], cfg["split"]
    timings: dict[str, float] = {}
    t0 = time.perf_counter()

    tic = time.perf_counter()
    tx = load_transactions(paths["primary_transactions"], COLUMNS)
    timings["load_s"] = time.perf_counter() - tic

    tic = time.perf_counter()
    panel = preprocess_transactions(tx)
    timings["preprocess_s"] = time.perf_counter() - tic

    tic = time.perf_counter()
    plan = make_split_plan(
        panel["date"].max(), fcfg["horizon_days"],
        scfg["n_validation_windows"], scfg["n_holdout_windows"],
    )
    feature_args = {
        "horizon_days": fcfg["horizon_days"],
        "min_history_days": fcfg["min_history_days"],
    }
    origins = default_origins(panel, **feature_args, step_days=fcfg["origin_step_days"])
    eval_origins = plan["validation_origins"] + plan["holdout_origins"]
    feats = build_features(panel, origins.union(eval_origins), **feature_args)
    feats["split"] = assign_split(feats, plan)
    timings["features_s"] = time.perf_counter() - tic

    tic = time.perf_counter()
    initial = load_reference_table(
        Path(paths["raw_dir"]) / "accounts.csv", ["account_id", "initial_balance"]
    ).set_index("account_id")["initial_balance"]
    balances = build_daily_balances(
        load_transactions(paths["primary_transactions"], BALANCE_COLUMNS), initial,
        end_date=panel["date"].max(),
    )
    timings["balances_s"] = time.perf_counter() - tic

    tic = time.perf_counter()
    panel_path = ROOT / paths["daily_cashflow"]
    feats_path = ROOT / paths["cashflow_features"]
    panel_path.parent.mkdir(parents=True, exist_ok=True)
    feats_path.parent.mkdir(parents=True, exist_ok=True)
    balances_path = ROOT / paths["daily_balances"]
    panel.to_parquet(panel_path, index=False)
    feats.to_parquet(feats_path, index=False)
    balances.to_parquet(balances_path, index=False)
    timings["write_s"] = time.perf_counter() - tic

    # ---- verification on the full dataset
    tic = time.perf_counter()
    r: dict = {"config": {"features": fcfg, "split": scfg}}
    tx["amount"] = pd.to_numeric(tx["amount"])
    raw_sum = tx.groupby("account_id")["amount"].sum()
    panel_sum = panel.groupby("account_id")[TARGET_COL].sum().reindex(raw_sum.index)
    first_tx = pd.to_datetime(tx["timestamp"]).dt.normalize().groupby(tx["account_id"]).min()
    span = panel.groupby("account_id")["date"].agg(["min", "max"])
    fees = tx["transaction_type"] == "fee"
    r["panel"] = {
        "transactions": len(tx),
        "accounts": int(panel["account_id"].nunique()),
        "rows": len(panel),
        "date_min": panel["date"].min().date().isoformat(),
        "date_max": panel["date"].max().date().isoformat(),
        "days_with_transactions": int((panel["n_transactions"] > 0).sum()),
        "zero_filled_days": int((panel["n_transactions"] == 0).sum()),
        "n_transactions_sum": int(panel["n_transactions"].sum()),
        "total_amount_raw_usd": round(float(tx["amount"].sum()), 2),
        "total_target_usd": round(float(panel[TARGET_COL].sum()), 2),
        "max_abs_account_sum_diff_usd": float((panel_sum - raw_sum).abs().max()),
        "rows_before_first_transaction": int((span["min"] != first_tx.reindex(span.index)).sum()),
        "accounts_not_ending_at_date_max": int((span["max"] != panel["date"].max()).sum()),
        "fee_rows_included": int(fees.sum()),
        "fee_amount_included_usd": round(float(tx.loc[fees, "amount"].sum()), 2),
        "file_bytes": panel_path.stat().st_size,
    }
    by_origin = feats[feats["horizon"] == 1].groupby("origin")
    r["features"] = {
        "rows": len(feats),
        "columns": list(feats.columns),
        "feature_columns": FEATURE_COLUMNS,
        "n_origins": int(feats["origin"].nunique()),
        "origin_min": feats["origin"].min().date().isoformat(),
        "origin_max": feats["origin"].max().date().isoformat(),
        "accounts_per_origin_min": int(by_origin.size().min()),
        "accounts_per_origin_max": int(by_origin.size().max()),
        "nan_cells_in_features": int(feats[FEATURE_COLUMNS].isna().sum().sum()),
        "nan_target": int(feats[TARGET_COL].isna().sum()),
        "balance_columns": [c for c in feats.columns if "balance" in c],
        "file_bytes": feats_path.stat().st_size,
        "summary": feats[FEATURE_COLUMNS + [TARGET_COL]]
        .describe().T[["mean", "std", "min", "max"]].round(4).to_dict("index"),
    }
    split_rows = feats.groupby("split").agg(
        rows=("account_id", "size"),
        origins=("origin", "nunique"),
        origin_min=("origin", "min"),
        origin_max=("origin", "max"),
        target_min=("target_date", "min"),
        target_max=("target_date", "max"),
    )
    r["split"] = {
        "plan": {k: _iso(v) for k, v in plan.items()},
        "holdout_independent": scfg["holdout_independent"],
        "blocks": {
            s: {k: _iso(v) if isinstance(v, pd.Timestamp) else int(v) for k, v in row.items()}
            for s, row in split_rows.to_dict("index").items()
        },
    }

    gap = (balances["recorded_eod_balance"] - balances["ledger_eod_balance"]).abs()
    rec = balances["balance_reconciled"]
    last_day = balances[balances["date"] == balances["date"].max()]
    acc_ever = balances.groupby("account_id")["balance_reconciled"].all()
    negative = balances["recorded_eod_balance"].round(2) < 0
    r["balances"] = {
        "rows": len(balances),
        "rows_match_panel_keys": bool(
            balances[["account_id", "date"]].equals(panel[["account_id", "date"]])
        ),
        "reconciled_rows": int(rec.sum()),
        "unreconciled_rows": int((~rec).sum()),
        "reconciled_share": round(float(rec.mean()), 4),
        "max_gap_reconciled_usd": _rounded_stat(gap[rec].max(), 4),
        "min_gap_unreconciled_usd": _rounded_stat(gap[~rec].min(), 4),
        "gap_unreconciled_p50_usd": _rounded_stat(gap[~rec].median(), 2),
        "accounts_reconciled_every_day": int(acc_ever.sum()),
        "accounts_reconciled_on_last_day": int(last_day["balance_reconciled"].sum()),
        "accounts_on_last_day": len(last_day),
        "negative_eod_share_reconciled": _rounded_stat(negative[rec].mean(), 4),
        "negative_eod_share_unreconciled": _rounded_stat(negative[~rec].mean(), 4),
        "file_bytes": balances_path.stat().st_size,
    }
    # Leakage check on real data: recompute the first holdout origin from truncated history.
    probe = plan["holdout_origins"][0]
    trunc = build_features(panel[panel["date"] < probe], [probe], **feature_args)
    full = feats[feats["origin"] == probe].reset_index(drop=True)
    leak_ok = trunc[FEATURE_COLUMNS].reset_index(drop=True).equals(full[FEATURE_COLUMNS])

    # Parity with the baseline backtest (same windows, cohort, actuals; lag_7 = last week).
    windows, preds = backtest_cashflow_baseline(
        aggregate_daily_cashflow(tx), n_windows=len(eval_origins),
        mean_weeks=cfg["cashflow_baseline"]["mean_weeks"], **feature_args,
    )
    eval_feats = feats[feats["split"].isin(["validation", "holdout"])]
    lw = preds[METHOD_LAST_WEEK].rename(columns={"date": "target_date"})
    merged = eval_feats.merge(
        lw, on=["account_id", "target_date"], how="outer", indicator=True, validate="one_to_one"
    )
    both = merged[merged["_merge"] == "both"]
    counts = eval_feats[eval_feats["horizon"] == 1].groupby("origin").size().tolist()
    if both.empty:
        raise SystemExit("no overlap with baseline")
    # NaNs must fail verification too; pandas max() would silently ignore them.
    errors = (both[[TARGET_COL, "lag_7"]].to_numpy() - both[["actual", "forecast"]].to_numpy())
    if not np.isfinite(errors).all():
        raise SystemExit("non-finite values in baseline comparison")
    target_error, lag_error = np.abs(errors).max(axis=0)
    r["checks"] = {
        "leakage_truncated_history_identical": bool(leak_ok),
        "leakage_probe_origin": probe.date().isoformat(),
        "baseline_window_starts_match": windows["start"].unique().tolist()
        == [o.date().isoformat() for o in plan["validation_origins"] + plan["holdout_origins"]],
        "baseline_accounts_per_window": windows.groupby("window")["n_accounts"].first().tolist(),
        "feature_accounts_per_window": counts,
        "rows_only_in_one_side": int((merged["_merge"] != "both").sum()),
        "max_abs_target_minus_baseline_actual": float(target_error),
        "max_abs_lag7_minus_last_week_forecast": float(lag_error),
    }
    timings["verify_s"] = time.perf_counter() - tic
    timings["total_s"] = time.perf_counter() - t0
    r["timings_s"] = {k: round(v, 2) for k, v in timings.items()}

    out = ROOT / paths["metrics_dir"] / "feature_pipeline_report.json"
    save_evaluation_report(r, str(out))
    print(json.dumps({k: v for k, v in r.items() if k != "features"}, indent=2, default=str))
    print(json.dumps({k: v for k, v in r["features"].items() if k != "summary"}, indent=2))
    print(pd.DataFrame(r["features"]["summary"]).T.to_string())
    print(f"Saved {panel_path}, {feats_path}, {out}")
    checks = r["checks"]
    if not (leak_ok and checks["baseline_window_starts_match"]
            and counts == checks["baseline_accounts_per_window"]
            and checks["rows_only_in_one_side"] == 0 and max(target_error, lag_error) <= 1e-8):
        raise SystemExit("verification failed")


if __name__ == "__main__":
    main()
