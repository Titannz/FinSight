"""End-to-end API -> engine checks on the real data and artifacts (SE-1, SE-5).

Needs the pipeline outputs (see conftest.py). The engine always uses its configured seed
(42) and 1,000 paths, so the same request must return byte-identical JSON.
"""

import json
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from finsight_api.app import create_app
from finsight_api.engine import PredictiveAiEngine
from finsight_api.schemas import PaymentRiskResponse
from finsight_api.settings import Settings

URL = "/v1/payment-risk"
DEMO_DAY = "2026-11-29"  # last observed day of the dataset (docs/ai1-raw.sha256)
J5 = {"account_id": "A00000181", "as_of_date": DEMO_DAY, "payment_amount": 500.0}
# The three cases printed by scripts/demo_payment_risk.py at the last observed day.
DEMO_CASES = [
    ("A00000181", "ok", "dataset_reconciled_eod"),
    ("A00001058", "insufficient_history", None),
    ("A00000001", "balance_unavailable", None),
]


def parse_strict(text: str) -> Any:
    """`json.loads` that fails on NaN/Infinity."""

    def reject(token: str) -> None:
        raise AssertionError(f"non-standard JSON constant {token}")

    return json.loads(text, parse_constant=reject)


def keys(value: Any, prefix: str = "") -> set[str]:
    """Dotted paths of every dict key in `value`."""
    if not isinstance(value, dict):
        return set()
    out = set()
    for k, v in value.items():
        out.add(prefix + k)
        out |= keys(v, f"{prefix}{k}.")
    return out


@pytest.fixture(scope="module")
def client(real_engine):
    app = create_app(engine_factory=lambda: real_engine, settings=Settings())
    with TestClient(app) as c:
        yield c


def test_meta_reports_the_loaded_data(client) -> None:
    meta = client.get("/v1/meta").json()
    assert meta["data_end_date"] == DEMO_DAY
    assert meta["default_method"] == "xgboost"
    assert meta["horizon_days"] == 7


@pytest.mark.parametrize(("account", "status", "source"), DEMO_CASES)
def test_demo_accounts(client, account: str, status: str, source: str | None) -> None:
    request = {"account_id": account, "as_of_date": DEMO_DAY, "payment_amount": 500.0}
    response = client.post(URL, json=request)
    assert response.status_code == 200
    body = parse_strict(response.text)
    assert body["status"] == status
    assert body["opening_balance"]["source"] == source
    assert len(body["forecast_dates"]) == 7
    if status == "insufficient_history":
        assert body["forecast"]["daily_net_cashflow_usd"] is None
        assert body["scenarios"] is None
        return
    assert len(body["forecast"]["daily_net_cashflow_usd"]) == 7
    if status == "balance_unavailable":
        assert body["scenarios"] is None
        assert [r["code"] for r in body["reasons"]] == ["balance_not_reconciled"]
        return
    no, paid = body["scenarios"]["no_payment"], body["scenarios"]["with_payment"]
    assert paid["balance_after_decision_usd"] == pytest.approx(
        body["opening_balance"]["value_usd"] - 500.0, abs=0.005)
    for a, b in zip(no["projected_eod_balance_usd"], paid["projected_eod_balance_usd"],
                    strict=True):
        assert a - b == pytest.approx(500.0, abs=0.011)  # paid once, cents rounding only
    increase = body["risk_change"]["prob_any_eod_negative_7d_increase_pp"]
    expected = 100 * (paid["prob_any_eod_negative_7d"] - no["prob_any_eod_negative_7d"])
    assert increase == pytest.approx(expected, abs=0.011)


@pytest.mark.parametrize(("account", "status", "source"), DEMO_CASES)
def test_api_returns_exactly_the_engine_result(client, real_engine, account: str, status: str,
                                               source: str | None) -> None:
    direct = real_engine.assess(account, date.fromisoformat(DEMO_DAY), 500.0)
    body = client.post(URL, json={"account_id": account, "as_of_date": DEMO_DAY,
                                  "payment_amount": 500.0}).json()
    assert body == PaymentRiskResponse.model_validate(direct).model_dump(mode="json")
    assert keys(direct) <= keys(body), "the API schema dropped engine fields"


def test_default_payment_day_is_the_first_forecast_day(client) -> None:
    default = client.post(URL, json=J5).json()
    assert client.post(URL, json={**J5, "payment_date": "2026-11-30"}).json() == default
    assert default["payment"]["date"] == "2026-11-30"
    assert default["payment"]["days_observed_from_payment_date"] == 7
    for scenario in default["scenarios"].values():  # not deferred: both pairs match
        assert scenario["balance_at_payment_time_usd"] == scenario["balance_after_decision_usd"]
        assert (scenario["negative_at_payment_time"]
                == scenario["negative_immediately_after_decision"])


def test_payment_date_defers_the_single_debit(client, real_engine) -> None:
    body = client.post(URL, json={**J5, "payment_date": "2026-12-03"}).json()
    direct = real_engine.assess("A00000181", date.fromisoformat(DEMO_DAY), 500.0,
                                payment_date=date(2026, 12, 3))
    assert body == PaymentRiskResponse.model_validate(direct).model_dump(mode="json")
    assert keys(direct) <= keys(body), "the API schema dropped engine fields"
    assert body["payment"] == {
        "amount_usd": 500.0,
        "timing": "debited_once_at_start_of_payment_date_before_its_cashflow",
        "date": "2026-12-03",
        "days_observed_from_payment_date": 4,
    }
    no, paid = body["scenarios"]["no_payment"], body["scenarios"]["with_payment"]
    k = body["forecast_dates"].index("2026-12-03")
    gaps = [a - b for a, b in zip(no["projected_eod_balance_usd"],
                                  paid["projected_eod_balance_usd"], strict=True)]
    assert gaps == pytest.approx([0.0] * k + [500.0] * (7 - k), abs=0.011)
    assert paid["balance_after_decision_usd"] == no["balance_after_decision_usd"]
    assert paid["balance_at_payment_time_usd"] == pytest.approx(
        no["projected_eod_balance_usd"][k - 1] - 500.0, abs=0.011)


@pytest.mark.parametrize("day", ["2026-11-29", "2026-12-07"])
def test_payment_date_outside_the_forecast_days_is_400(client, day: str) -> None:
    response = client.post(URL, json={**J5, "payment_date": day})
    assert response.status_code == 400
    assert "payment_date" in response.json()["error"]["message"]


def test_caller_balance_unlocks_risk_for_unreconciled_account(client) -> None:
    body = client.post(URL, json={"account_id": "A00000001", "as_of_date": "2026-11-22",
                                  "payment_amount": 300.0, "current_balance": 1000.0}).json()
    assert body["status"] == "ok"
    assert body["opening_balance"] == {"value_usd": 1000.0, "source": "caller",
                                       "negative": False}
    assert body["scenarios"]["with_payment"]["balance_after_decision_usd"] == 700.0


def test_results_are_reproducible_across_requests_and_reloads(client) -> None:
    request = {"account_id": "A00000181", "as_of_date": DEMO_DAY, "payment_amount": 500.0}
    first = client.post(URL, json=request).text
    assert client.post(URL, json=request).text == first
    reloaded = create_app(engine_factory=PredictiveAiEngine.load, settings=Settings())
    with TestClient(reloaded) as fresh:
        assert fresh.post(URL, json=request).text == first


def test_risk_never_decreases_when_the_payment_grows(client) -> None:
    """Same seed and paths for every amount (property A2-3 relies on)."""
    probs, baseline = [], set()
    for amount in [0.0, 100.0, 250.0, 500.0, 1000.0, 2000.0, 5000.0]:
        body = client.post(URL, json={"account_id": "A00000181", "as_of_date": DEMO_DAY,
                                      "payment_amount": amount}).json()
        probs.append(body["scenarios"]["with_payment"]["prob_any_eod_negative_7d"])
        baseline.add(body["scenarios"]["no_payment"]["prob_any_eod_negative_7d"])
    assert probs == sorted(probs)
    assert len(baseline) == 1 and probs[0] == baseline.pop()


def test_engine_rejections_are_400(client) -> None:
    response = client.post(URL, json={"account_id": "A00000181", "as_of_date": "2026-11-30",
                                      "payment_amount": 500.0})
    assert response.status_code == 400
    assert "last observed day" in response.json()["error"]["message"]


def test_unknown_account_is_a_data_status_not_an_error(client) -> None:
    body = client.post(URL, json={"account_id": "A99999999", "as_of_date": DEMO_DAY,
                                  "payment_amount": 500.0}).json()
    assert body["status"] == "insufficient_history"
    assert [r["code"] for r in body["reasons"]] == ["no_transaction_history"]
