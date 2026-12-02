"""Compare user goals with actual engine fields."""

import math
from decimal import Decimal

from .contract import MINIMUM_P05, PROBABILITY, _number, _object


def evaluate_goals(raw, goals):
    """Return independent goal comparisons for an ok engine result."""
    if raw["status"] != "ok" or goals is None:
        return []
    after = _object(_object(raw["scenarios"]).get("with_payment"))
    results = []
    specs = (
        ("min_buffer_usd", MINIMUM_P05, False),
        ("max_risk_pct", PROBABILITY, True),
        ("savings_target_usd", "balance_after_decision_usd", False),
    )
    for name, field, is_risk in specs:
        target = getattr(goals, name)
        if target is None:
            continue
        value = _number(after, field, 0 if is_risk else -math.inf, 1 if is_risk else math.inf)
        shown = float(Decimal(str(value)) * 100) if is_risk else value
        satisfied = shown <= target if is_risk else shown >= target
        results.append({"goal": name, "satisfied": satisfied,
                        "engine_value": shown, "goal_value": target})
    return results
