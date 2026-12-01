"""Run the 7-day net cashflow baseline backtest on data/raw/transactions.parquet."""
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.config import load_yaml_config  # noqa: E402
from predictive_ai.forecasting.cashflow import (  # noqa: E402
    backtest_cashflow_baseline,
    summarize_backtest,
)
from predictive_ai.models.baseline import aggregate_daily_cashflow  # noqa: E402
from predictive_ai.models.evaluation import save_evaluation_report  # noqa: E402


def main() -> None:
    """Backtest both baselines, print tables and save artifacts."""
    paths = load_yaml_config("configs/project.yaml")["paths"]
    cfg = load_yaml_config("configs/model.yaml")["cashflow_baseline"]
    tx = pd.read_parquet(
        ROOT / paths["primary_transactions"], columns=["account_id", "timestamp", "amount"]
    )
    daily = aggregate_daily_cashflow(tx)
    windows, preds = backtest_cashflow_baseline(
        daily, cfg["horizon_days"], cfg["n_windows"], cfg["min_history_days"], cfg["mean_weeks"]
    )
    summary = summarize_backtest(preds)
    out = ROOT / paths["metrics_dir"]
    out.mkdir(parents=True, exist_ok=True)  # fresh clones have no artifacts/
    windows.to_csv(out / "cashflow_baseline_windows.csv", index=False)
    summary.to_csv(out / "cashflow_baseline_summary.csv", index=False)
    save_evaluation_report(
        {"windows": windows.to_dict("records"), "summary": summary.to_dict("records")},
        str(out / "cashflow_baseline_report.json"),
    )
    pd.set_option("display.width", 200)
    print(windows.round(2).to_string(index=False))
    print(summary.round(2).to_string(index=False))
    # Example: highest-activity eligible account in the last window, both methods.
    last = windows["window"].max()
    ex = {m: d[d["window"] == last] for m, d in preds.items()}
    base = next(iter(ex.values()))
    acct = base.groupby("account_id")["actual"].apply(lambda s: s.abs().sum()).idxmax()
    table = base[base["account_id"] == acct][["account_id", "date", "actual"]].copy()
    for m, d in ex.items():
        table[m] = d[d["account_id"] == acct]["forecast"].to_numpy()
    table["date"] = table["date"].dt.date
    print(table.round(2).to_string(index=False))
    print(table.drop(columns=["account_id", "date"]).sum().round(2).to_string())


if __name__ == "__main__":
    main()
