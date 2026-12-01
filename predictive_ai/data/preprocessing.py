"""Data cleaning, normalization, and time-series aggregation preprocessing."""
import numpy as np
import pandas as pd

TARGET_COL = "daily_net_cashflow"
DATASET_CURRENCY = "USD"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"
REQUIRED_COLUMNS = ("account_id", "timestamp", "amount", "currency")
PANEL_COLUMNS = ("account_id", "date", TARGET_COL, "n_transactions")


def _dated_amounts(transactions: pd.DataFrame) -> pd.DataFrame:
    dates = pd.to_datetime(transactions["timestamp"], format=TIMESTAMP_FORMAT)
    if dates.isna().any():
        raise ValueError("timestamp contains missing values")
    amounts = pd.to_numeric(transactions["amount"], errors="raise").astype(float)
    if not np.isfinite(amounts).all():
        raise ValueError("amount contains non-finite values")
    if transactions["account_id"].isna().any():
        raise ValueError("account_id contains missing values")
    return transactions.assign(date=dates.dt.normalize(), amount=amounts)


def _daily_totals(transactions: pd.DataFrame) -> pd.DataFrame:
    return _dated_amounts(transactions).groupby(["account_id", "date"], as_index=False).agg(
        net_cashflow=("amount", "sum"), n_transactions=("amount", "size")
    )


def aggregate_daily_cashflow(transactions: pd.DataFrame) -> pd.DataFrame:
    """Sum finite, signed amounts by account and calendar day."""
    return _daily_totals(transactions).drop(columns="n_transactions")


def _check_transactions(df: pd.DataFrame) -> None:
    missing = set(REQUIRED_COLUMNS) - set(df.columns)
    if missing:
        raise ValueError(f"transactions missing columns: {sorted(missing)}")
    currencies = set(df["currency"].unique())
    if currencies - {DATASET_CURRENCY}:
        raise ValueError(f"Only USD is supported, found: {sorted(currencies)}")
    if "transaction_id" in df.columns and df["transaction_id"].duplicated().any():
        raise ValueError("transaction_id contains duplicates")



def preprocess_transactions(
    df: pd.DataFrame, end_date: str | pd.Timestamp | None = None
) -> pd.DataFrame:
    """Build the daily panel: one row per account per day, signed USD sum as the target.

    Each account spans its first transaction date to `end_date` (default: last date in the
    data). Days without transactions inside that span get 0; no rows are created before the
    first transaction. Fees and all other rows are kept as recorded; balance fields are unused.
    Columns: `account_id`, `date`, `daily_net_cashflow`, `n_transactions`.
    """
    _check_transactions(df)
    daily = _daily_totals(df)
    end = daily["date"].max() if end_date is None else pd.Timestamp(end_date)
    if end != end.normalize():
        raise ValueError("end_date must be a calendar day")
    if (daily["date"] > end).any():
        raise ValueError("transactions exist after end_date")

    panel = _account_day_grid(daily.groupby("account_id")["date"].min(), end)
    panel = panel.merge(daily, on=["account_id", "date"], how="left", validate="one_to_one")
    panel[TARGET_COL] = panel.pop("net_cashflow").fillna(0.0)
    panel["n_transactions"] = panel["n_transactions"].fillna(0).astype("int32")
    return panel[list(PANEL_COLUMNS)]


def _account_day_grid(first: pd.Series, end: pd.Timestamp) -> pd.DataFrame:
    """One row per account per day from `first[account]` to `end`, inclusive."""
    n = ((end - first).dt.days + 1).to_numpy()
    offsets = np.arange(n.sum()) - np.repeat(np.cumsum(n) - n, n)
    return pd.DataFrame(
        {
            "account_id": np.repeat(first.index.to_numpy(), n),
            "date": np.repeat(first.to_numpy(), n) + offsets.astype("timedelta64[D]"),
        }
    )


BALANCE_COLUMNS = (
    "account_id",
    "date",
    "recorded_eod_balance",
    "ledger_eod_balance",
    "balance_reconciled",
)


def build_daily_balances(
    transactions: pd.DataFrame,
    initial_balance: pd.Series,
    end_date: str | pd.Timestamp | None = None,
    tolerance_usd: float = 1.0,
) -> pd.DataFrame:
    """End-of-day balances per account from its first transaction day to `end_date`.

    `transactions` must keep the physical row order of the source file: in that order the
    dataset chains `balance_after_transaction` (verified by scripts/check_balance_integrity.py).
    `initial_balance` (indexed by `account_id`) is the balance before the first transaction.

    - `recorded_eod_balance`: balance after the latest-posted row dated on or before the day,
      using only rows up to that day (point-in-time; never a later snapshot).
    - `ledger_eod_balance`: `initial_balance` plus the cumulative signed `amount` by date.
    - `balance_reconciled`: both agree within `tolerance_usd`. False from the first fee whose
      amount did not move the recorded balance, and on days where a next-day row was posted
      before the day's last row.

    Days without transactions carry the previous balance. Balance fields are never features.
    """
    need = ["account_id", "timestamp", "amount", "balance_after_transaction"]
    missing = set(need) - set(transactions.columns)
    if missing:
        raise ValueError(f"transactions missing columns: {sorted(missing)}")
    df = _dated_amounts(transactions[need]).reset_index(drop=True)
    df["balance_after_transaction"] = pd.to_numeric(df["balance_after_transaction"])
    if not np.isfinite(df[["amount", "balance_after_transaction"]].to_numpy(float)).all():
        raise ValueError("amount and balance_after_transaction must be finite")
    unknown = set(df["account_id"].unique()) - set(initial_balance.index)
    if unknown:
        raise ValueError(f"{len(unknown)} account(s) have no initial balance")
    df["pos"] = np.arange(len(df))
    day = df.groupby(["account_id", "date"]).agg(
        flow=("amount", "sum"), last_pos=("pos", "max")
    )
    acct = day.index.get_level_values("account_id")
    # Latest posting position among all rows dated <= day.
    upto = day.groupby(level="account_id")["last_pos"].cummax().to_numpy()
    day["recorded_eod_balance"] = df["balance_after_transaction"].to_numpy()[upto]
    day["ledger_eod_balance"] = (
        initial_balance.reindex(acct).to_numpy()
        + day.groupby(level="account_id")["flow"].cumsum().to_numpy()
    )
    day = day.reset_index()
    end = day["date"].max() if end_date is None else pd.Timestamp(end_date)
    if (day["date"] > end).any():
        raise ValueError("transactions exist after end_date")
    grid = _account_day_grid(day.groupby("account_id")["date"].min(), end)
    out = grid.merge(
        day[["account_id", "date", "recorded_eod_balance", "ledger_eod_balance"]],
        on=["account_id", "date"],
        how="left",
        validate="one_to_one",
    )
    cols = ["recorded_eod_balance", "ledger_eod_balance"]
    out[cols] = out.groupby("account_id")[cols].ffill()
    gap = (out["recorded_eod_balance"] - out["ledger_eod_balance"]).abs()
    out["balance_reconciled"] = gap <= tolerance_usd
    return out[list(BALANCE_COLUMNS)]
