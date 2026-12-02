"""Coordinate deterministic risk, goal, conflict and explanation agents."""

from dataclasses import asdict, dataclass

from .decision import DEFAULT_POLICY, RiskPolicy
from .explanation_agent import explain
from .goal_agent import evaluate_goals
from .goals import UserGoals
from .risk_agent import evaluate_risk, risk_output


@dataclass
class DecisionResult:
    """Decision and JSON-serializable evidence log."""

    action: str | None
    message: str
    figures: dict | None
    conflicts: list[dict]
    log: list[dict]


def run_decision(
    *, assess, account_id: str, as_of: str, amount_usd: float,
    goals: UserGoals | None = None, current_balance: float | None = None,
    policy: RiskPolicy = DEFAULT_POLICY,
) -> DecisionResult:
    """Assess risk, compare goals, disclose conflicts and explain the result."""
    raw, rec, alternative, calls = evaluate_risk(
        assess, account_id, as_of, amount_usd, current_balance, policy, goals,
    )
    log = [{
        "agent": "risk",
        "input": {"account_id": account_id, "as_of": as_of, "amount_usd": amount_usd,
                  "current_balance": current_balance, "policy": asdict(policy)},
        "output": risk_output(rec, alternative, calls),
        "note": "Engine responses include each tested amount.",
    }]
    if rec.status != "ok":
        return DecisionResult(None, rec.message, rec.figures, [], log)

    goal_results = evaluate_goals(raw, goals)
    log.append({"agent": "goal", "input": asdict(goals) if goals else {},
                "output": goal_results, "note": "Compared against the requested assessment."})
    conflicts = []
    if rec.action == "proceed":
        conflicts.extend({"type": "unmet_goal", **item}
                         for item in goal_results if not item["satisfied"])
    if (goals and goals.max_risk_pct is not None
            and goals.max_risk_pct < policy.max_absolute_risk_pct):
        conflicts.append({"type": "stricter_risk_tolerance", "goal": "max_risk_pct",
                          "goal_value": goals.max_risk_pct,
                          "policy_value": policy.max_absolute_risk_pct})
    action = "caution" if conflicts and rec.action == "proceed" else rec.action
    log.append({"agent": "conflict", "input": {"policy_action": rec.action, "goals": goal_results},
                "output": {"action": action, "conflicts": conflicts},
                "note": "A conflict never makes the decision more permissive."})
    message = explain(rec, goal_results, conflicts)
    if goals is not None and alternative and alternative.get("reason") == "goals_unattainable":
        message += " Không có khoản chi nào đáp ứng tất cả mục tiêu ngay cả khi không chi."
    log.append({"agent": "explanation", "input": {"recommendation": rec.message,
                "goals": goal_results, "conflicts": conflicts},
                "output": {"message": message}, "note": "Numbers come from recorded inputs."})
    return DecisionResult(action, message, {"risk": rec.figures, "goals": goal_results,
                                           "alternative": alternative}, conflicts, log)
