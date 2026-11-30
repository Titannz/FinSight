"""Hand-computed tests for the 7-day net cashflow baselines."""
import pandas as pd
import pytest

from predictive_ai.forecasting.cashflow import backtest_cashflow_baseline, summarize_backtest
from predictive_ai.models.baseline import (
    METHOD_LAST_WEEK,
    METHOD_MEAN_4W,
    aggregate_daily_cashflow,
)

JAN = "2026-01-{:02d}T10:00:00"
FEB = "2026-02-{:02d}T23:59:59"


def _transactions() -> pd.DataFrame:
    rows = [
        # A: first on Jan 1 (eligible). Same weekday as Feb 1: Jan 25, 18, 11, 4.
        ("A", JAN.format(1), 100.0),
        ("A", JAN.format(25), 50.0),
        ("A", JAN.format(25), -10.0),  # Jan 25 sums to 40
        ("A", JAN.format(18), -20.0),
        ("A", JAN.format(4), 80.0),
        ("A", FEB.format(1), 10.0),
        ("A", FEB.format(7), 5.0),
        # B: first on Jan 10, only 22 days before Feb 1 -> excluded.
        ("B", JAN.format(10), 7.0),
        # C: first on Jan 4, exactly 28 days before Feb 1 -> included.
        ("C", JAN.format(4), -8.0),
    ]
    return pd.DataFrame(rows, columns=["account_id", "timestamp", "amount"])


def test_backtest_matches_hand_calculation() -> None:
    """One window: A and C eligible, B excluded; MAEs computed by hand."""
    daily = aggregate_daily_cashflow(_transactions())
    windows, preds = backtest_cashflow_baseline(daily, n_windows=1)
    by_method = windows.set_index("method")
    assert (by_method["n_accounts"] == 2).all()
    assert set(preds[METHOD_MEAN_4W]["account_id"]) == {"A", "C"}
    # Mean of 4 weeks: day errors 15 + 5 + 2 over 14 account-days; week errors 10 and 2.
    assert by_method.loc[METHOD_MEAN_4W, "mae_daily_usd"] == pytest.approx(22 / 14)
    assert by_method.loc[METHOD_MEAN_4W, "mae_7d_total_usd"] == pytest.approx(6.0)
    # Last week: day errors 30 + 5 + 0; week errors 25 and 0.
    assert by_method.loc[METHOD_LAST_WEEK, "mae_daily_usd"] == pytest.approx(35 / 14)
    assert by_method.loc[METHOD_LAST_WEEK, "mae_7d_total_usd"] == pytest.approx(12.5)
    a_first = preds[METHOD_MEAN_4W].query("account_id == 'A'").iloc[0]
    assert a_first["forecast"] == pytest.approx(25.0)
    assert a_first["actual"] == pytest.approx(10.0)
    assert summarize_backtest(preds).set_index("method").loc[
        METHOD_MEAN_4W, "n_account_weeks"
    ] == 2
