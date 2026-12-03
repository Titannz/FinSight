"""Tests for the demo persona profiles served to the FinBot frontend."""
import json

import pandas as pd
import pytest

from predictive_ai.config import PROJECT_ROOT
from predictive_ai.data.loader import load_transactions
from predictive_ai.data.profiles import SPEND_COLUMNS, build_user_profile, load_personas
from predictive_ai.forecasting.cashflow import assess_payment_risk, default_risk_context
from predictive_ai.models.baseline import STATUS_OK
from predictive_ai.models.training import METADATA_FILE

AS_OF = "2026-11-29"
CONFIG = {
    "as_of_date": AS_OF,
    "currency": "USD",
    "personas": {
        "user_01": {"account_id": "A", "name": "Nguyễn Văn A", "persona_tag": "tag"},
    },
    "category_labels": {"dining": "Ăn uống", "shopping": "Mua sắm"},
}


def _tx(rows: list[tuple]) -> pd.DataFrame:
    """(id, account, timestamp, amount, type, merchant, category) rows."""
    return pd.DataFrame(rows, columns=list(SPEND_COLUMNS))


def _balances(value: float = 123.456, reconciled: bool = False) -> pd.DataFrame:
    return pd.DataFrame({
        "account_id": ["A", "A", "B"],
        "date": pd.to_datetime(["2026-11-28", AS_OF, AS_OF]),
        "recorded_eod_balance": [1.0, value, 999.0],
        "ledger_eod_balance": [1.0, value, 999.0],
        "balance_reconciled": [True, reconciled, True],
    })


def test_profile_by_hand() -> None:
    """Spending only, positive amounts, this-month total and newest-first list."""
    tx = _tx([
        ("t1", "A", "2026-10-31T23:00:00", -50.0, "card_payment", "Old", "dining"),   # last month
        ("t2", "A", "2026-11-02T09:00:00", -10.005, "card_payment", "Cafe", "dining"),
        ("t3", "A", "2026-11-10T09:00:00", -20.0, "fee", "Bank", "finance"),   # fee counts
        ("t4", "A", "2026-11-29T20:00:00", -5.5, "card_payment", "Shop", "shopping"),
        ("t5", "A", "2026-11-29T08:00:00", 900.0, "ach_credit", "Employer", "income"),  # credit
        ("t6", "A", "2026-11-15T09:00:00", -300.0, "internal_transfer", "Self", "finance"),
        ("t7", "A", "2026-11-30T09:00:00", -999.0, "card_payment", "Future", "dining"),   # after D
        ("t8", "B", "2026-11-20T09:00:00", -77.0, "card_payment", "Other", "dining"),   # other acct
    ])
    p = build_user_profile("user_01", CONFIG, tx, _balances())
    assert p["balance"] == 123.46 and p["balance_as_of"] == AS_OF
    assert p["balance_source"] == "bank_recorded_end_of_day" and p["balance_reconciled"] is False
    assert p["total_spent_this_month"] == pytest.approx(10.005 + 20.0 + 5.5, abs=0.006)
    assert [t["id"] for t in p["transactions"]] == ["t4", "t3", "t2", "t1"]
    assert p["transactions"][0] == {
        "id": "t4", "date": AS_OF, "merchant": "Shop", "category": "Mua sắm",
        "amount": 5.5, "is_anomaly": False,
    }
    assert [t["category"] for t in p["transactions"]] == ["Mua sắm", "Khác", "Ăn uống", "Ăn uống"]
    assert (p["user_id"], p["name"], p["currency"]) == ("user_01", "Nguyễn Văn A", "USD")
    json.dumps(p, allow_nan=False)


def test_profile_limits_list_but_not_total() -> None:
    """`max_transactions` trims the list only; the monthly total still counts every debit."""
    rows = [(f"t{i}", "A", f"2026-11-{i:02d}T10:00:00", -1.0, "card_payment", "M", "dining")
            for i in range(1, 21)]
    p = build_user_profile("user_01", CONFIG, _tx(rows), _balances(), max_transactions=5)
    assert len(p["transactions"]) == 5 and p["total_spent_this_month"] == 20.0
    assert [t["date"] for t in p["transactions"]][0] == "2026-11-20"


def test_profile_errors() -> None:
    """Unknown persona, missing columns or missing balance fail loudly."""
    tx = _tx([("t1", "A", "2026-11-02T09:00:00", -1.0, "card_payment", "M", "dining")])
    with pytest.raises(KeyError):
        build_user_profile("user_99", CONFIG, tx, _balances())
    with pytest.raises(ValueError, match="missing columns"):
        build_user_profile("user_01", CONFIG, tx.drop(columns="category"), _balances())
    with pytest.raises(ValueError, match="No balance"):
        build_user_profile("user_01", CONFIG, tx, _balances().iloc[[0, 2]])


def test_personas_config_is_valid(tmp_path) -> None:
    """The shipped config loads; duplicate accounts and missing fields are rejected."""
    cfg = load_personas()
    assert sorted(cfg["personas"]) == ["user_01", "user_02", "user_03"] and cfg["currency"] == "USD"
    bad = tmp_path / "p.yaml"
    bad.write_text("as_of_date: '2026-11-29'\ncurrency: USD\npersonas:\n"
                   "  a: {account_id: X, name: n, persona_tag: t}\n"
                   "  b: {account_id: X, name: n, persona_tag: t}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="share an account"):
        load_personas(str(bad))
    bad.write_text("as_of_date: '2026-11-29'\npersonas:\n  a: {account_id: X}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="need account_id"):
        load_personas(str(bad))


# ---------------------------------------------------------------- committed fixtures

FIXTURES = PROJECT_ROOT / "tests" / "fixtures"
USERS = ["user_01", "user_02", "user_03"]
PROFILE_KEYS = {"user_id", "name", "persona_tag", "account_id", "currency", "balance",
                "balance_as_of", "balance_source", "balance_reconciled", "total_spent_this_month",
                "transactions"}
TX_KEYS = {"id", "date", "merchant", "category", "amount", "is_anomaly"}


def _strict(path):
    def reject(value):
        raise ValueError(f"non-standard JSON constant {value}")

    return json.loads(path.read_text(encoding="utf-8"), parse_constant=reject)


@pytest.mark.parametrize("user", USERS)
def test_committed_profiles_follow_frontend_spec(user: str) -> None:
    """Fixture profiles carry the spec fields; spending is positive; risk fixture matches it."""
    p = _strict(FIXTURES / "profiles" / f"{user}.json")
    assert set(p) == PROFILE_KEYS and p["user_id"] == user and p["currency"] == "USD"
    assert 0 < len(p["transactions"]) <= 15 and p["total_spent_this_month"] > 0
    assert all(set(t) == TX_KEYS and t["amount"] > 0 and not t["is_anomaly"]
               for t in p["transactions"])
    dates = [t["date"] for t in p["transactions"]]
    assert dates == sorted(dates, reverse=True) and dates[0] <= p["balance_as_of"]
    risk = _strict(FIXTURES / f"risk_{user}.json")
    assert risk["status"] == STATUS_OK and risk["account_id"] == p["account_id"]
    assert risk["opening_balance"] == {"value_usd": p["balance"], "source": "caller",
                                       "negative": p["balance"] < 0}


RAW = PROJECT_ROOT / "data" / "raw" / "transactions.parquet"
MODEL = PROJECT_ROOT / "artifacts" / "models" / "cashflow_forecaster" / METADATA_FILE
PROCESSED = PROJECT_ROOT / "data" / "processed" / "daily_balances.parquet"


@pytest.mark.skipif(not (RAW.is_file() and MODEL.is_file() and PROCESSED.is_file()),
                    reason="needs data/raw, data/processed and artifacts (handoff doc, section 9)")
@pytest.mark.parametrize("user", USERS)
def test_committed_fixtures_match_data_and_engine(user: str) -> None:
    """Profile and risk fixtures equal what the data and the engine produce now."""
    config = load_personas()
    account = config["personas"][user]["account_id"]
    ctx = default_risk_context()
    tx = load_transactions(RAW, list(SPEND_COLUMNS))
    profile = build_user_profile(user, config, tx[tx["account_id"] == account], ctx.balances)
    assert profile == _strict(FIXTURES / "profiles" / f"{user}.json")
    risk = assess_payment_risk(account, config["as_of_date"], 500.0, profile["balance"],
                               context=ctx)
    assert risk == _strict(FIXTURES / f"risk_{user}.json")
