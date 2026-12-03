"""Build the frontend `UserProfile` of a demo persona from dataset transactions and balances.

Shape follows `GET /api/users/{user_id}` in the FinBot spec (snake_case, spending as positive
numbers). Amounts stay in USD, the dataset currency. Only data dated on or before `as_of` is
used, and the balance is the bank-recorded end-of-day balance of that day.
"""
from typing import Any

import pandas as pd

from predictive_ai.config import load_yaml_config

SPEND_COLUMNS = ("transaction_id", "account_id", "timestamp", "amount", "transaction_type",
                 "merchant_name", "category")
DEFAULT_LABEL = "Khác"
MAX_TRANSACTIONS = 15


def load_personas(path: str = "configs/personas.yaml") -> dict[str, Any]:
    """Load persona mapping, labels and as-of date; checks the structure."""
    cfg = load_yaml_config(path)
    personas = cfg.get("personas")
    if not personas or not all({"account_id", "name", "persona_tag"} <= set(p)
                               for p in personas.values()):
        raise ValueError("personas need account_id, name and persona_tag")
    accounts = [p["account_id"] for p in personas.values()]
    if len(set(accounts)) != len(accounts):
        raise ValueError("two personas share an account")
    pd.Timestamp(cfg["as_of_date"])
    return cfg


def _money(value: float) -> float:
    return round(float(value), 2)


def build_user_profile(
    user_id: str,
    config: dict[str, Any],
    transactions: pd.DataFrame,
    balances: pd.DataFrame,
    max_transactions: int = MAX_TRANSACTIONS,
) -> dict[str, Any]:
    """Return the profile of persona `user_id` as of `config["as_of_date"]`.

    `transactions` has the `SPEND_COLUMNS`; `balances` is the `build_daily_balances` output.
    Spending means debits (negative `amount`, fees included) except internal transfers.
    `total_spent_this_month` sums them from the first of the month to the as-of day;
    `transactions` lists the latest `max_transactions` of them. `is_anomaly` is always False:
    the dataset has no anomaly or fraud labels.
    """
    if user_id not in config["personas"]:
        raise KeyError(f"Unknown user_id {user_id!r}")
    persona = config["personas"][user_id]
    account = persona["account_id"]
    as_of = pd.Timestamp(config["as_of_date"])
    missing = set(SPEND_COLUMNS) - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions missing columns: {sorted(missing)}")

    rows = transactions[transactions["account_id"] == account].copy()
    rows["date"] = pd.to_datetime(rows["timestamp"].str[:10])
    rows = rows[rows["date"] <= as_of]
    spend = rows[(rows["amount"] < 0) & (rows["transaction_type"] != "internal_transfer")]
    month = spend[spend["date"] >= as_of.replace(day=1)]
    latest = spend.sort_values(["date", "timestamp", "transaction_id"], ascending=False)
    latest = latest.head(max_transactions)

    bal = balances[(balances["account_id"] == account) & (balances["date"] == as_of)]
    if bal.empty:
        raise ValueError(f"No balance for {account} on {as_of.date()}")
    labels = config.get("category_labels", {})
    return {
        "user_id": user_id,
        "name": persona["name"],
        "persona_tag": persona["persona_tag"],
        "account_id": account,
        "currency": config["currency"],
        "balance": _money(bal["recorded_eod_balance"].iloc[0]),
        "balance_as_of": as_of.date().isoformat(),
        "balance_source": "bank_recorded_end_of_day",
        "balance_reconciled": bool(bal["balance_reconciled"].iloc[0]),
        "total_spent_this_month": _money(-month["amount"].sum()),
        "transactions": [
            {
                "id": str(r.transaction_id),
                "date": r.date.date().isoformat(),
                "merchant": str(r.merchant_name),
                "category": labels.get(r.category, DEFAULT_LABEL),
                "amount": _money(-r.amount),
                "is_anomaly": False,
            }
            for r in latest.itertuples()
        ],
    }
