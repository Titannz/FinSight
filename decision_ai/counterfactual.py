"""Search a fixed engine snapshot for the largest acceptable whole-cent payment."""

import math
from collections.abc import Callable
from dataclasses import asdict
from itertools import count

from .contract import MAX_SAFE_INTEGER, parse_ai1_result
from .decision import DEFAULT_POLICY, RiskPolicy, _recommend_ok


def _cents(amount: float) -> int:
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 0 <= amount < 2**52:
        raise ValueError("Expected a non-negative USD amount representable in whole cents")
    scaled = amount * 100
    whole = math.floor(scaled)
    cents = whole + (scaled - whole >= 0.5)  # Math.round for non-negative numbers
    if cents >= 2**52 or cents / 100 != amount:
        raise ValueError("Expected a non-negative USD amount representable in whole cents")
    return cents


def find_max_affordable_amount(
    assess: Callable[[float], dict], policy: RiskPolicy = DEFAULT_POLICY, *,
    requested_amount_usd: float = 0, max_calls: int = 20,
    meets_goals: Callable[[dict], bool] | None = None,
) -> dict:
    """Return the TS-shaped search result, or the original non-ok engine response."""
    if (isinstance(max_calls, bool) or not isinstance(max_calls, (int, float))
            or not 1 <= max_calls <= MAX_SAFE_INTEGER or int(max_calls) != max_calls):
        raise ValueError("Expected max_calls >= 1 and a safe integer")
    candidate = _cents(requested_amount_usd)
    balance = None
    best = None
    lowest_rejected = math.inf
    low = high = 0

    for calls in count(1):
        raw = assess(candidate / 100)
        parsed = parse_ai1_result(raw)
        if parsed["status"] != "ok":
            return raw
        recommendation = _recommend_ok(parsed, policy)
        amount = parsed["payment"]["amount_usd"]
        if amount != candidate / 100:
            raise ValueError("AI 1 returned a different payment amount")
        if balance is None:
            balance = parsed["opening_balance"]["value_usd"]
            high = _cents(max(0, balance))
        elif balance != parsed["opening_balance"]["value_usd"]:
            raise ValueError("Opening balance changed during search")

        assessment = {"amountUsd": amount, "recommendation": asdict(recommendation)}
        goals_met = meets_goals(raw) if meets_goals is not None else True
        if recommendation.action == "proceed" and amount <= balance and goals_met:
            if candidate > lowest_rejected:
                return {"found": False, "reason": "monotonicity_violation", "calls": calls}
            best = assessment
            if calls == 1:
                return {"found": True, **best, "calls": calls}
            low = candidate + 1
        else:
            if best is not None and amount < best["amountUsd"]:
                return {"found": False, "reason": "monotonicity_violation", "calls": calls}
            if candidate == 0:
                if not goals_met:
                    return {"found": False, "reason": "goals_unattainable",
                            **assessment, "calls": calls}
                return {"found": False, "reason": "baseline_risk_too_high",
                        **assessment, "calls": calls}
            lowest_rejected = min(lowest_rejected, candidate)
            if calls > 1:
                high = min(high, lowest_rejected - 1)

        if best is not None and low > high:
            return {"found": True, **best, "calls": calls}
        if calls == max_calls:
            if best is not None:
                return {"found": True, **best, "calls": calls, "exhausted": True}
            return {"found": False, "reason": "call_budget_exhausted", "calls": calls,
                    "exhausted": True}

        # Keep the final probe for zero when no tested payment has qualified yet.
        candidate = 0 if best is None and calls + 1 == max_calls else (low + high) // 2
        if candidate == lowest_rejected:
            high = lowest_rejected - 1
            candidate = (low + high) // 2
