"""Tests for the multi-agent decision flow and number provenance."""

import json
import re
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import pytest

from decision_ai.goals import UserGoals
from decision_ai.orchestrator import run_decision

FIXTURES = Path(__file__).parent / "fixtures"


def fixture(name):
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def result(assess, goals=None):
    return run_decision(assess=assess, account_id="A00000181", as_of="2026-11-29",
                        amount_usd=500, goals=goals)


def fake(amount):
    raw = fixture("ok")
    raw["payment"]["amount_usd"] = amount
    if amount < 500:
        raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0
        raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0
    return raw


def assert_provenance(message, log):
    values = set()
    def collect(value):
        if isinstance(value, dict):
            for item in value.values():
                collect(item)
        elif isinstance(value, list):
            for item in value:
                collect(item)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            values.add(round(abs(value), 8))
    risk = log[0]
    collect(risk["input"])
    for call in risk["output"]["calls"]:
        collect(call["response"])
    if len(log) > 1:
        collect(log[1]["input"])
    for token in re.findall(r"(?<![\w])−?\d+(?:\.\d{3})*(?:,\d+)?%?", message):
        percent = token.endswith("%")
        number = float(token.removesuffix("%").replace("−", "-").replace(".", "").replace(",", "."))
        assert round(abs(number) / (100 if percent else 1), 8) in values or (
            percent and round(abs(number), 8) in values
        ), token


def test_j5_and_log():
    assess = Mock(side_effect=lambda account, date, amount, balance: fake(amount))
    answer = result(assess)
    assert answer.action == "caution"
    assert "0,0% lên 6,3%" in answer.message and "6,3 điểm phần trăm" in answer.message
    assert [entry["agent"] for entry in answer.log] == ["risk", "goal", "conflict", "explanation"]
    json.dumps(asdict(answer), allow_nan=False)
    assert_provenance(answer.message, answer.log)
    assert answer.figures["alternative"]["found"]


def test_satisfied_goals():
    goals = UserGoals(min_buffer_usd=0, max_risk_pct=10, savings_target_usd=700)
    def assess(account, date, amount, balance):
        raw = fake(0)
        raw["payment"]["amount_usd"] = amount
        raw["scenarios"]["with_payment"]["min_eod_balance_7d_p05_usd"] = 1
        return raw
    answer = result(assess, goals)
    assert answer.action == "proceed" and not answer.conflicts
    assert all(item["satisfied"] for item in answer.figures["goals"])
    assert_provenance(answer.message, answer.log)


def test_goal_violation_escalates_proceed():
    def assess(account, date, amount, balance):
        return fake(0) | {"payment": {"amount_usd": amount}}
    answer = result(assess, UserGoals(savings_target_usd=900))
    assert answer.action == "caution"
    assert answer.conflicts[0]["goal"] == "savings_target_usd"
    assert "784,81 USD" in answer.message and "900,00 USD" in answer.message
    assert_provenance(answer.message, answer.log)


def test_stricter_tolerance_even_if_satisfied():
    def assess(account, date, amount, balance):
        return fake(0) | {"payment": {"amount_usd": amount}}
    answer = result(assess, UserGoals(max_risk_pct=5))
    assert answer.action == "caution"
    assert answer.conflicts[0]["type"] == "stricter_risk_tolerance"
    assert_provenance(answer.message, answer.log)


@pytest.mark.parametrize("name", [
    "balance_unavailable", "insufficient_history", "artifact_unavailable",
    "artifact_unavailable_partial_forecast",
])
def test_non_ok_stops(name):
    raw = fixture(name)
    assess = Mock(return_value=raw)
    answer = result(assess, UserGoals(max_risk_pct=5))
    assert answer.action is None and not answer.conflicts and len(answer.log) == 1
    assert "goals" not in (answer.figures or {})
    assess.assert_called_once()


@pytest.mark.parametrize(("name", "value"), [
    ("max_risk_pct", 101), ("max_risk_pct", -1), ("max_risk_pct", float("nan")),
    ("min_buffer_usd", float("inf")), ("savings_target_usd", -1),
    ("savings_target_usd", True),
])
def test_invalid_goals(name, value):
    with pytest.raises(ValueError):
        UserGoals(**{name: value})


def test_boundaries_and_no_downgrade():
    raw = fixture("ok")
    after = raw["scenarios"]["with_payment"]
    goals = UserGoals(min_buffer_usd=0, max_risk_pct=6.3, savings_target_usd=784.81)
    after["min_eod_balance_7d_p05_usd"] = 0
    assess = Mock(side_effect=lambda account, date, amount, balance: deepcopy(raw)
                  | {"payment": {"amount_usd": amount}})
    answer = result(assess, goals)
    assert answer.action == "caution"
    assert all(item["satisfied"] for item in answer.figures["goals"])


def test_risk_goal_decimal_boundary():
    raw = fixture("ok")
    raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0.29
    assess = Mock(side_effect=lambda account, date, amount, balance: deepcopy(raw)
                  | {"payment": {"amount_usd": amount}})
    answer = result(assess, UserGoals(max_risk_pct=29))
    assert answer.figures["goals"][0]["engine_value"] == 29
    assert answer.figures["goals"][0]["satisfied"]


def goal_search_response(account, date, amount, balance):
    raw = fixture("ok")
    raw["payment"]["amount_usd"] = amount
    raw["opening_balance"]["value_usd"] = 1000
    after = raw["scenarios"]["with_payment"]
    after["balance_after_decision_usd"] = round(1000 - amount, 2)
    after["min_eod_balance_7d_p05_usd"] = round(800 - amount, 2)
    after["prob_any_eod_negative_7d"] = 0 if amount <= 200 else 0.03
    raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0 if amount <= 200 else 3
    return raw


def test_counterfactual_requires_savings_goal_and_preserves_selected_response():
    assess = Mock(side_effect=goal_search_response)
    answer = result(assess, UserGoals(savings_target_usd=900))
    alternative = answer.figures["alternative"]
    assert alternative["found"]
    assert alternative["amountUsd"] == 100
    assert alternative["engine_response"] == goal_search_response(None, None, 100, None)
    assert alternative["goal_results"][0]["engine_value"] == 900
    assert alternative["goal_results"][0]["satisfied"]
    assert len(answer.log[0]["output"]["calls"]) <= 20


def test_no_goal_can_be_met_at_zero_reports_no_suggestion():
    answer = result(goal_search_response, UserGoals(savings_target_usd=1001))
    alternative = answer.figures["alternative"]
    assert not alternative["found"]
    assert alternative["reason"] == "goals_unattainable"
    assert "không chi" in answer.message
    assert answer.log[0]["output"]["calls"][-1]["amount_usd"] == 0


def test_no_goals_keeps_policy_only_maximum():
    answer = result(goal_search_response)
    alternative = answer.figures["alternative"]
    assert alternative["found"] and alternative["amountUsd"] == 200
    assert "engine_response" not in alternative


@pytest.mark.parametrize(("goals", "expected"), [
    (UserGoals(min_buffer_usd=650), 150),
    (UserGoals(max_risk_pct=0), 200),
    (UserGoals(min_buffer_usd=650, savings_target_usd=900), 100),
])
def test_search_checks_each_goal(goals, expected):
    answer = result(goal_search_response, goals)
    alternative = answer.figures["alternative"]
    assert alternative["amountUsd"] == expected
    assert all(item["satisfied"] for item in alternative["goal_results"])


def test_goal_violation_starts_search_even_when_policy_proceeds():
    def assess(account, date, amount, balance):
        raw = goal_search_response(account, date, amount, balance)
        raw["scenarios"]["with_payment"]["prob_any_eod_negative_7d"] = 0
        raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = 0
        return raw
    answer = result(assess, UserGoals(savings_target_usd=900))
    assert answer.action == "caution"
    assert answer.figures["alternative"]["amountUsd"] == 100
