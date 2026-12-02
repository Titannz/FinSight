"""Assess the requested payment and search for a policy-acceptable alternative."""

from dataclasses import asdict

from .counterfactual import find_max_affordable_amount
from .decision import recommend
from .goal_agent import evaluate_goals


def evaluate_risk(assess, account_id, as_of, amount_usd, current_balance, policy, goals=None):
    """Return engine calls, recommendation, and any counterfactual search result."""
    calls = []

    def evaluate(amount):
        raw = assess(account_id, as_of, amount, current_balance)
        calls.append({"amount_usd": amount, "response": raw})
        return raw

    raw = evaluate(amount_usd)
    recommendation = recommend(raw, policy)
    alternative = None
    initial_goals = evaluate_goals(raw, goals)
    if recommendation.status == "ok" and (
        recommendation.action != "proceed" or any(not item["satisfied"] for item in initial_goals)
    ):
        # Reuse the original assessment and retain every subsequent engine response.
        first = True

        def cached_assess(amount):
            nonlocal first
            if first:
                first = False
                return raw
            return evaluate(amount)

        def meets_goals(candidate):
            return all(item["satisfied"] for item in evaluate_goals(candidate, goals))

        alternative = find_max_affordable_amount(
            cached_assess, policy, requested_amount_usd=amount_usd,
            meets_goals=meets_goals if goals is not None else None,
        )
        if goals is not None and alternative.get("found"):
            chosen = next(call["response"] for call in reversed(calls)
                          if call["amount_usd"] == alternative["amountUsd"])
            alternative["goal_results"] = evaluate_goals(chosen, goals)
            alternative["engine_response"] = chosen
    return raw, recommendation, alternative, calls


def risk_output(recommendation, alternative, calls):
    """Produce the JSON-compatible risk agent output."""
    output = asdict(recommendation)
    if recommendation.status != "ok":
        output = {"status": recommendation.status, "message": recommendation.message,
                  "reasons": recommendation.reasons, "figures": recommendation.figures}
    return {"recommendation": output if recommendation.status == "ok" else None,
            "missing": output if recommendation.status != "ok" else None,
            "alternative": alternative, "calls": calls}
