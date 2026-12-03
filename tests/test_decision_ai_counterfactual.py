"""Counterfactual parity with the TypeScript tests and shared engine fixtures."""

import json
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import pytest

from decision_ai import find_max_affordable_amount, recommend

FIXTURES = Path(__file__).parent / "fixtures"


def response(amount: float, boundary: float = 3.71, baseline: float = 0) -> dict:
    raw = json.loads((FIXTURES / "ok.json").read_text(encoding="utf-8"))
    increase = 3 if amount > boundary else 0
    raw["payment"]["amount_usd"] = amount
    raw["opening_balance"]["value_usd"] = 10.24
    raw["scenarios"]["no_payment"]["prob_any_eod_negative_7d"] = baseline
    raw["scenarios"]["with_payment"].update({
        "prob_any_eod_negative_7d": baseline + increase / 100,
        "negative_immediately_after_decision": amount > 10.24,
        "min_eod_balance_7d_p05_usd": -float(amount),  # JS negation preserves signed zero.
    })
    raw["risk_change"]["prob_any_eod_negative_7d_increase_pp"] = increase
    return raw


@pytest.mark.parametrize("boundary", [0, 0.01, 3.71, 10.23, 10.24])
def test_finds_exact_boundary(boundary) -> None:
    assess = Mock(side_effect=lambda amount: response(amount, boundary))
    result = find_max_affordable_amount(assess, requested_amount_usd=12)
    assert result == {"found": True, "amountUsd": boundary, "calls": assess.call_count,
                      "recommendation": asdict(recommend(response(boundary, boundary)))}
    amounts = [call.args[0] for call in assess.call_args_list]
    assert amounts[0] == 12 and boundary in amounts
    assert all(0 <= amount <= 10.24 for amount in amounts[1:])
    assert assess.call_count <= 13


@pytest.mark.parametrize("requested", [0, 1.25])
def test_first_assessment_is_acceptable(requested) -> None:
    assess = Mock(side_effect=response)
    result = find_max_affordable_amount(assess, requested_amount_usd=requested)
    assert result["found"] and result["amountUsd"] == requested and result["calls"] == 1
    assess.assert_called_once_with(requested)


@pytest.mark.parametrize("fixture", [
    "balance_unavailable", "insufficient_history", "artifact_unavailable",
    "artifact_unavailable_partial_forecast",
])
def test_non_ok_returns_original_without_another_call(fixture) -> None:
    raw = json.loads((FIXTURES / f"{fixture}.json").read_text(encoding="utf-8"))
    assess = Mock(return_value=raw)
    amount = raw["payment"]["amount_usd"]
    assert find_max_affordable_amount(assess, requested_amount_usd=amount) is raw
    assess.assert_called_once_with(amount)


def test_excessive_baseline() -> None:
    assess = Mock(side_effect=lambda amount: response(amount, baseline=0.4))
    result = find_max_affordable_amount(assess, requested_amount_usd=5)
    assert result == {
        "found": False, "reason": "baseline_risk_too_high", "amountUsd": 0,
        "calls": assess.call_count,
        "recommendation": asdict(recommend(response(0, baseline=0.4))),
    }
    assert assess.call_args.args == (0,)


def test_exhaustion_with_and_without_a_best_amount() -> None:
    assess = Mock(side_effect=lambda amount: response(amount, 7))
    assert find_max_affordable_amount(assess, requested_amount_usd=10, max_calls=3) == {
        "found": True, "exhausted": True, "amountUsd": 5.12, "calls": 3,
        "recommendation": asdict(recommend(response(5.12, 7))),
    }
    assert [c.args[0] for c in assess.call_args_list] == [10, 5.12, 7.68]
    assert find_max_affordable_amount(assess, requested_amount_usd=10, max_calls=1) == {
        "found": False, "reason": "call_budget_exhausted", "calls": 1, "exhausted": True,
    }


def test_monotonicity_violation() -> None:
    assess = Mock(side_effect=lambda amount: response(amount, 0 if amount == 1 else 7))
    assert find_max_affordable_amount(assess, requested_amount_usd=1) == {
        "found": False, "reason": "monotonicity_violation", "calls": 2,
    }


@pytest.mark.parametrize("amount", [-0.01, 0.001, float("inf"), True, 2**52 / 100])
def test_invalid_amount_before_assessment(amount) -> None:
    assess = Mock()
    with pytest.raises(ValueError):
        find_max_affordable_amount(assess, requested_amount_usd=amount)
    assess.assert_not_called()


@pytest.mark.parametrize("limit", [0, 1.5, True, 2**53])
def test_invalid_budget(limit) -> None:
    with pytest.raises(ValueError):
        find_max_affordable_amount(response, max_calls=limit)


def test_rejects_different_amount_and_changing_balance() -> None:
    with pytest.raises(ValueError, match="different payment amount"):
        find_max_affordable_amount(lambda amount: response(amount + 1))
    changed = response(5.12)
    changed["opening_balance"]["value_usd"] = 20
    with pytest.raises(ValueError, match="Opening balance changed"):
        assess = Mock(side_effect=[response(12), changed])
        find_max_affordable_amount(assess, requested_amount_usd=12)
