"""Validate the decision-relevant projection of the AI 1 JSON contract."""

import math
from typing import Any

PROBABILITY = "prob_any_eod_negative_7d"
INCREASE = "prob_any_eod_negative_7d_increase_pp"
MINIMUM_P05 = "min_eod_balance_7d_p05_usd"
IMMEDIATE = "negative_immediately_after_decision"
MAX_SAFE_INTEGER = 2**53 - 1
FLAGS = (
    "horizon_validated", "as_of_weekday_evaluated",
    "forecast_out_of_sample", "risk_residuals_precede_as_of",
)


def _object(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("Expected an object in the AI 1 result")
    return value


def _number(fields: dict, key: str, low: float = -math.inf, high: float = math.inf) -> float:
    value = fields.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid AI 1 number: {key}")
    try:
        number = float(value)  # Engine JSON numbers have binary64 semantics in the reference.
    except OverflowError as exc:
        raise ValueError(f"Invalid AI 1 number: {key}") from exc
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"Invalid AI 1 number: {key}")
    return number


def _flag(fields: dict, key: str) -> bool:
    value = fields.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"Invalid AI 1 flag: {key}")
    return value


def parse_ai1_result(value: object) -> dict[str, Any]:
    """Return the validated TS projection, ignoring additional engine fields."""
    raw = _object(value)
    status = raw.get("status")
    if status not in ("ok", "balance_unavailable", "insufficient_history", "artifact_unavailable"):
        raise ValueError(f"Unknown AI 1 status: {status}")
    if raw.get("currency") != "USD":
        raise ValueError("Expected AI 1 currency USD")
    if not isinstance(raw.get("reasons"), list):
        raise ValueError("Expected AI 1 reasons array")
    reasons = []
    for entry in raw["reasons"]:
        reason = _object(entry)
        if not isinstance(reason.get("code"), str) or not isinstance(reason.get("message"), str):
            raise ValueError("Invalid AI 1 reason")
        reasons.append({"code": reason["code"], "message": reason["message"]})

    result = {"status": status, "currency": raw["currency"], "reasons": reasons}
    if status != "ok":
        for key in ("scenarios", "risk_change"):
            if key not in raw or raw[key] is not None:
                raise ValueError("Expected null risk data")
            result[key] = None
        if status == "insufficient_history":
            days = _number(_object(raw.get("forecast")), "required_history_days", 1)
            if not days.is_integer() or days > MAX_SAFE_INTEGER:
                raise ValueError("Expected whole required_history_days")
            result["forecast"] = {"required_history_days": int(days)}
        return result

    scenarios = _object(raw.get("scenarios"))
    before = _object(scenarios.get("no_payment"))
    after = _object(scenarios.get("with_payment"))
    flags = _object(raw.get("evaluation_flags"))
    return {
        **result,
        "opening_balance": {"value_usd": _number(_object(raw.get("opening_balance")), "value_usd")},
        "payment": {"amount_usd": _number(_object(raw.get("payment")), "amount_usd", 0)},
        "scenarios": {
            "no_payment": {PROBABILITY: _number(before, PROBABILITY, 0, 1)},
            "with_payment": {
                PROBABILITY: _number(after, PROBABILITY, 0, 1),
                MINIMUM_P05: _number(after, MINIMUM_P05),
                IMMEDIATE: _flag(after, IMMEDIATE),
            },
        },
        "risk_change": {INCREASE: _number(_object(raw.get("risk_change")), INCREASE, 0, 100)},
        "evaluation_flags": {key: _flag(flags, key) for key in FLAGS},
    }
