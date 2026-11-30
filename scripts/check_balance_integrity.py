"""Read-only check of amount sign semantics and balance_after_transaction consistency.

Writes artifacts/metrics/balance_integrity_report.json. Never modifies data/raw/.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.config import load_yaml_config  # noqa: E402
from predictive_ai.models.evaluation import save_evaluation_report  # noqa: E402

TOL = 0.011  # USD: one cent plus float noise
COLS = [
    "transaction_id", "account_id", "customer_id", "timestamp", "amount", "transaction_type",
    "currency", "balance_after_transaction",
]


def _chain_mismatch(tx: pd.DataFrame, initial: pd.Series) -> tuple[pd.Series, pd.Series]:
    """Per-row balance step and (step - amount), with the first row chained to initial."""
    prev = tx.groupby("account_id", sort=False)["balance_after_transaction"].shift()
    prev = prev.fillna(tx["account_id"].map(initial))
    step = tx["balance_after_transaction"] - prev
    return step, step - tx["amount"]


def main() -> None:
    """Run the checks, print a summary and save the JSON report."""
    paths = load_yaml_config("configs/project.yaml")["paths"]
    raw = ROOT / paths["raw_dir"]
    tx = pd.read_parquet(ROOT / paths["primary_transactions"], columns=COLS)
    tx["file_row"] = np.arange(len(tx))
    acc = pd.read_csv(raw / "accounts.csv").set_index("account_id")
    r: dict = {"n_transactions": len(tx), "n_accounts": len(acc)}
    r["currencies"] = sorted(tx["currency"].unique().tolist())

    # 1. Sign semantics by transaction type.
    sign = tx.groupby("transaction_type")["amount"].agg(
        n="size", share_positive=lambda s: float((s > 0).mean()),
        share_zero=lambda s: float((s == 0).mean()),
    )
    r["sign_by_type"] = sign.round(6).to_dict("index")
    transfers = tx[tx["transaction_type"] == "internal_transfer"]
    out, inn = transfers[transfers["amount"] < 0], transfers[transfers["amount"] > 0]
    pairs = out.merge(inn, on=["customer_id", "timestamp"], suffixes=("_out", "_in"))
    pairs = pairs[(pairs["amount_out"] + pairs["amount_in"]).abs() < 0.005]
    pairs = pairs[pairs["account_id_out"] != pairs["account_id_in"]]
    r["internal_transfers"] = {"out": len(out), "in": len(inn), "matched_pairs": len(pairs)}

    # 2. Balance chain under two orderings.
    initial = acc["initial_balance"]
    by_time = tx.sort_values(["account_id", "timestamp", "transaction_id"], kind="stable")
    by_file = tx.sort_values(["account_id", "file_row"], kind="stable")
    _, d_time = _chain_mismatch(by_time, initial)
    step, d_file = _chain_mismatch(by_file, initial)
    r["mismatch_rows_timestamp_order"] = int((d_time.abs() > TOL).sum())
    r["mismatch_rows_file_order"] = int((d_file.abs() > TOL).sum())
    unapplied = (by_file["transaction_type"] == "fee") & (step.abs() < TOL)
    other = d_file[~unapplied]
    r["file_order"] = {
        "fee_rows": int((by_file["transaction_type"] == "fee").sum()),
        "fee_rows_balance_unchanged": int(unapplied.sum()),
        "fee_rows_balance_unchanged_usd": round(float(by_file.loc[unapplied, "amount"].sum()), 2),
        "other_rows_mismatch": int((other.abs() > TOL).sum()),
        "other_rows_max_abs_diff": round(float(other.abs().max()), 6),
    }
    t = by_file.assign(date=by_file["timestamp"].str[:10])
    nxt = t.groupby("account_id", sort=False)[["timestamp", "date"]].shift(-1)
    inv = nxt["timestamp"] < t["timestamp"]
    r["file_order_time_inversions"] = {
        "adjacent_pairs": int(inv.sum()),
        "same_day": int((inv & (nxt["date"] == t["date"])).sum()),
        "accounts_time_sorted_in_file": int(
            t.groupby("account_id")["timestamp"].apply(lambda s: s.is_monotonic_increasing).sum()
        ),
        "accounts_with_transactions": int(tx["account_id"].nunique()),
    }

    # 3. Account-level snapshot checks.
    last = by_file.groupby("account_id", sort=False).tail(1).set_index("account_id")
    gap_last = acc.loc[last.index, "current_balance"] - last["balance_after_transaction"]
    total = tx.groupby("account_id")["amount"].sum().reindex(acc.index, fill_value=0.0)
    applied = by_file[~unapplied].groupby("account_id")["amount"].sum()
    applied = applied.reindex(acc.index, fill_value=0.0)
    delta = acc["current_balance"] - acc["initial_balance"]
    resid = delta - applied
    r["accounts"] = {
        "current_minus_last_balance_after_max_abs": round(float(gap_last.abs().max()), 6),
        "mismatch_vs_sum_amount": int(((delta - total).abs() > TOL).sum()),
        "mismatch_vs_sum_applied_amount": int((resid.abs() > TOL).sum()),
        "max_abs_residual_vs_applied_usd": round(float(resid.abs().max()), 4),
        "mismatch_by_account_type_timestamp_order": (
            by_time.assign(bad=d_time.abs() > TOL)
            .join(acc["account_type"], on="account_id")
            .groupby("account_type")["bad"].mean().round(6).to_dict()
        ),
    }
    out_path = ROOT / paths["metrics_dir"] / "balance_integrity_report.json"
    save_evaluation_report(r, str(out_path))
    print(json.dumps(r, indent=2))
    print(f"Saved {out_path}")


if __name__ == "__main__":
    main()
