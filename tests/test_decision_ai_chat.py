"""Chat integration with shared engine fixtures and synthetic chart series."""

import json
import re
import unicodedata
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

from decision_ai.chat import handle_payment_risk

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def ok_response(amount):
    raw = fixture("ok")
    raw["payment"]["amount_usd"] = amount
    raw["forecast_dates"] = [f"2026-12-0{day}" for day in range(1, 8)]
    for index, name in enumerate(("no_payment", "with_payment")):
        raw["scenarios"][name]["projected_eod_balance_usd"] = list(range(index, index + 7))
    if amount != 500:
        raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0
        raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0
    return raw


def assert_reply_numbers_are_from_sources(reply, sources, message):
    values = {float(value) for value in re.findall(r"\d+(?:\.\d+)?", message)}
    def collect(value):
        if isinstance(value, dict):
            for child in value.values():
                collect(child)
        elif isinstance(value, list):
            for child in value:
                collect(child)
        elif isinstance(value, (float, int)) and not isinstance(value, bool):
            values.add(abs(value))
            values.add(abs(value * 100))
    collect(sources)
    for value in re.findall(r"(?<![\w])\d+(?:\.\d{3})*(?:,\d+)?", reply):
        assert float(value.replace(".", "").replace(",", ".")) in values


def test_demo_copies_chart_and_uses_counterfactual():
    calls = []
    responses = []
    def assess(account, date, amount, balance):
        calls.append((account, date, amount, balance))
        raw = ok_response(amount)
        responses.append(raw)
        return raw
    raw = ok_response(500)
    answer = handle_payment_risk("user_01", "chi 500 USD", assess=assess, session={})
    assert answer.recommendation.action == "caution"
    assert "6,3 điểm phần trăm" in answer.reply
    assert_reply_numbers_are_from_sources(answer.reply, responses, "chi 500 USD")
    assert calls[0] == ("A00000181", "2026-11-29", 500, None)
    data = answer.widget["riskData"]
    assert data["forecast_dates"] == raw["forecast_dates"]
    for name in ("no_payment", "with_payment"):
        assert data["scenarios"][name]["projected_eod_balance_usd"] == (
            raw["scenarios"][name]["projected_eod_balance_usd"]
        )
        assert data["scenarios"][name]["prob_any_eod_negative_7d"] == (
            raw["scenarios"][name]["prob_any_eod_negative_7d"]
        )
    assert set(answer.http_payload()) == {"reply", "widget"}
    assert answer.widget["type"] == "risk"


@pytest.mark.parametrize("action", ["proceed", "caution", "avoid"])
def test_reply_number_provenance_for_actions(action):
    responses = []
    def assess(account, date, amount, balance):
        raw = ok_response(amount)
        if action == "proceed":
            raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0
            raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0
        if action == "avoid" and amount == 500:
            raw["scenarios"]["with_payment"]["negative_immediately_after_decision"] = True
        responses.append(raw)
        return raw
    answer = handle_payment_risk("user_01", "chi 500 USD", assess=assess, session={})
    assert answer.recommendation.action == action
    assert_reply_numbers_are_from_sources(answer.reply, responses, "chi 500 USD")


@pytest.mark.parametrize("name", [
    "balance_unavailable", "insufficient_history", "artifact_unavailable",
    "artifact_unavailable_partial_forecast",
])
def test_non_ok(name):
    raw = fixture(name)
    assess = Mock(return_value=raw)
    answer = handle_payment_risk("user_01", "chi 500 USD", assess=assess, session={})
    assert answer.widget == {"type": "none"}
    assert answer.recommendation.reasons == raw["reasons"]
    if name == "insufficient_history":
        assert "28 ngày" in answer.reply


def test_pending_balance():
    assess = Mock(side_effect=[fixture("balance_unavailable"), ok_response(100)])
    session = {}
    handle_payment_risk("user_02", "chi 100 USD", assess=assess, session=session)
    assert handle_payment_risk("user_02", "500 nghìn", assess=assess, session=session).widget == {
        "type": "none",
    }
    assert assess.call_count == 1
    result = handle_payment_risk("user_02", "số dư 500 USD", assess=assess, session=session)
    assert result.widget["type"] == "risk"
    assert assess.call_args.args == ("A00000001", "2026-11-29", 100, 500)
    assert not session


def test_pending_balance_accepts_decomposed_usd_word():
    assess = Mock(side_effect=[fixture("balance_unavailable"), ok_response(100)])
    session = {}
    handle_payment_risk("user_02", "chi 100 USD", assess=assess, session=session)
    message = unicodedata.normalize("NFD", "số dư 500 đô")
    answer = handle_payment_risk("user_02", message, assess=assess, session=session)
    assert answer.widget["type"] == "risk"
    assert assess.call_args.args == ("A00000001", "2026-11-29", 100, 500)


@pytest.mark.parametrize(("user", "account"), [
    ("user_01", "A00000181"), ("user_02", "A00000001"), ("user_03", "A00001058"),
])
def test_mapping(user, account):
    assess = Mock(return_value=fixture("insufficient_history"))
    handle_payment_risk(user, "chi 100 USD", assess=assess, session={})
    assert assess.call_args.args == (account, "2026-11-29", 100, None)


@pytest.mark.parametrize(("message", "amount"), [
    ("chi tiêu 500 USD có thiếu tiền không", 500),
    ("thanh toán 1.250,50 USD", 1250.5),
])
def test_parsed_payment_reaches_engine(message, amount):
    assess = Mock(return_value=fixture("insufficient_history"))
    result = handle_payment_risk("user_01", message, assess=assess, session={})
    assert result.widget == {"type": "none"}
    assert assess.call_args.args == ("A00000181", "2026-11-29", amount, None)


def test_unknown_and_clarification_do_not_assess():
    assess = Mock()
    assert handle_payment_risk("unknown", "chi 5 USD", assess=assess, session={}).widget == {
        "type": "none",
    }
    assert handle_payment_risk("user_01", "chi 5k", assess=assess, session={}).widget == {
        "type": "none",
    }
    assess.assert_not_called()


def test_new_payment_clears_pending():
    session = {}
    assess = Mock(return_value=fixture("balance_unavailable"))
    handle_payment_risk("user_01", "chi 100 USD", assess=assess, session=session)
    handle_payment_risk("user_01", "chi 200", assess=assess, session=session)
    assert session == {}
    assert assess.call_count == 1


def test_counterfactual_does_not_mutate_engine_data():
    raw = ok_response(500)
    snapshot = deepcopy(raw)
    def assess(account, date, amount, balance):
        return raw if amount == 500 else ok_response(amount)
    handle_payment_risk("user_01", "chi 500 USD", assess=assess, session={})
    assert raw == snapshot
