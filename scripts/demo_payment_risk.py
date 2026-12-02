"""Demo of `assess_payment_risk` on the real dataset; prints JSON results.

Without arguments it runs three cases at the last observed day:
an eligible account with a reconciled dataset balance, an account with too little history,
and an account whose dataset balance does not reconcile (no caller balance).

Example:
    python scripts/demo_payment_risk.py --account-id A00000001 --as-of 2026-11-29 \
        --amount 300 --balance 1000
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from predictive_ai.forecasting.cashflow import (  # noqa: E402
    assess_payment_risk,
    default_risk_context,
)

DEMO_AMOUNT_USD = 500.0


def _pick_demo_accounts(as_of: pd.Timestamp) -> dict[str, str]:
    """Deterministic demo accounts at `as_of` (first ID by sort order in each group)."""
    ctx = default_risk_context()
    first = ctx.panel.groupby("account_id")["date"].min()
    history = (as_of + pd.Timedelta(days=1) - first).dt.days
    bal = ctx.balances[ctx.balances["date"] == as_of].set_index("account_id")
    eligible = history[history >= ctx.min_history_days].index
    ok = bal.loc[bal.index.intersection(eligible)]
    ok = ok[ok["balance_reconciled"] & ok["recorded_eod_balance"].between(200, 1500)]
    return {
        "eligible_reconciled": sorted(ok.index)[0],
        "insufficient_history": sorted(history[(history > 0)
                                               & (history < ctx.min_history_days)].index)[0],
        "balance_not_reconciled": sorted(bal.index[~bal["balance_reconciled"]]
                                         .intersection(eligible))[0],
    }


def main() -> None:
    """Parse arguments and print one or three JSON results."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--account-id")
    parser.add_argument("--as-of", help="as-of day D (YYYY-MM-DD); default: last observed day")
    parser.add_argument("--amount", type=float, default=DEMO_AMOUNT_USD, help="payment, USD")
    parser.add_argument("--balance", type=float, help="confirmed balance at close of D, USD")
    parser.add_argument("--method", help="xgboost, mean_4_same_weekday, last_week_same_weekday")
    args = parser.parse_args()
    ctx = default_risk_context()
    as_of = pd.Timestamp(args.as_of) if args.as_of else ctx.panel["date"].max()
    if args.account_id:
        cases = {"request": args.account_id}
    else:
        cases = _pick_demo_accounts(as_of)
    out = {
        name: assess_payment_risk(
            account, as_of, args.amount, args.balance, context=ctx, method=args.method
        )
        for name, account in cases.items()
    }
    print(json.dumps(out, indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
