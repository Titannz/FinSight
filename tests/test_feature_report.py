"""Verify the feature pipeline as a team member would run it, on a small ledger."""
import json

import numpy as np
import pandas as pd
import pytest

from predictive_ai.config import load_yaml_config
from scripts import build_features as pipeline


@pytest.mark.parametrize(("offset", "corrupt"), [(0, None), (50, None), (0, "actual"), (0, "lag")])
def test_configured_windows_and_baseline_parity(tmp_path, monkeypatch, offset, corrupt) -> None:
    model = load_yaml_config("configs/model.yaml")
    model["features"].update(horizon_days=3, min_history_days=35, origin_step_days=7)
    model["split"].update(n_validation_windows=2, n_holdout_windows=2)
    dates = pd.date_range("2026-01-01", periods=75)
    tx = pd.DataFrame({
        "timestamp": dates.strftime("%Y-%m-%dT12:00:00"), "account_id": "A",
        "transaction_id": np.arange(len(dates)), "transaction_type": "card_payment",
        "amount": 1.0, "balance_after_transaction": np.arange(1, 76) + offset, "currency": "USD",
    })
    tx.to_parquet(tmp_path / "tx.parquet")
    pd.DataFrame({"account_id": ["A"], "initial_balance": [0]}).to_csv(
        tmp_path / "accounts.csv", index=False
    )
    paths = {"raw_dir": tmp_path, "metrics_dir": tmp_path,
             "primary_transactions": tmp_path / "tx.parquet"}
    for name in ("daily_balances", "daily_cashflow", "cashflow_features"):
        paths[name] = tmp_path / f"{name}.parquet"
    monkeypatch.setattr(pipeline, "load_yaml_config",
                        lambda p: model if "model" in p else {"paths": paths})
    if corrupt:
        original = pipeline.backtest_cashflow_baseline

        def mismatched_reference(*args, **kwargs):
            windows, forecasts = original(*args, **kwargs)
            col = "forecast" if corrupt == "lag" else "actual"
            forecasts[pipeline.METHOD_LAST_WEEK][col] += 1
            return windows, forecasts

        monkeypatch.setattr(pipeline, "backtest_cashflow_baseline", mismatched_reference)
        with pytest.raises(SystemExit, match="verification failed"):
            pipeline.main()
    else:
        pipeline.main()
        report = json.loads((tmp_path / "feature_pipeline_report.json").read_text())
        assert report["checks"]["baseline_accounts_per_window"] == [1, 1, 1, 1]
        balances = report["balances"]
        assert balances["unreconciled_rows"] == (75 if offset else 0)
        if offset:
            assert balances["max_gap_reconciled_usd"] is None
            assert balances["negative_eod_share_reconciled"] is None
        else:
            assert balances["min_gap_unreconciled_usd"] is None
            assert balances["negative_eod_share_unreconciled"] is None
