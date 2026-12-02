"""Adapt chat requests to the AI 1 engine and AI 2 decision layer."""

from collections.abc import Callable
from dataclasses import dataclass

from .counterfactual import find_max_affordable_amount
from .decision import DEFAULT_POLICY, Recommendation, RiskPolicy, _format_number, recommend
from .intent import _usd_amount, parse_payment_question

# Proposed demo mapping, awaiting SE confirmation.
PERSONA_ACCOUNTS = {
    "user_01": "A00000181",
    "user_02": "A00000001",
    "user_03": "A00001058",
}
_PENDING = "payment_risk_pending"


@dataclass
class ChatReply:
    """HTTP reply and optional internal recommendation."""

    reply: str
    widget: dict
    recommendation: Recommendation | None = None

    def http_payload(self) -> dict:
        """Return only the fields intended for the chat API."""
        return {"reply": self.reply, "widget": self.widget}


def handle_payment_risk(
    user_id: str, message: str, *, assess: Callable, session: dict,
    policy: RiskPolicy = DEFAULT_POLICY, as_of: str = "2026-11-29",
) -> ChatReply | None:
    """Handle payment risk or return None for the existing chat router."""
    account = PERSONA_ACCOUNTS.get(user_id)
    if account is None:
        return ChatReply("Không tìm thấy tài khoản cho người dùng này.", {"type": "none"})
    question = parse_payment_question(message)
    pending = session.get(_PENDING)
    balance = None
    if question.intent == "payment_risk":
        session.pop(_PENDING, None)
        if question.clarification:
            return ChatReply(question.clarification, {"type": "none"})
        amount = question.amount_usd
    elif pending and pending["user_id"] == user_id:
        balance = _usd_amount(message, signed=True)
        if balance is None:
            return ChatReply(
                "Vui lòng nhập số dư USD đã xác nhận tại cuối ngày đánh giá.",
                {"type": "none"},
            )
        account, as_of, amount = pending["account"], pending["date"], pending["amount"]
    else:
        return None
    raw = assess(account, as_of, amount, balance)
    decision = recommend(raw, policy)
    if decision.status == "balance_unavailable":
        session[_PENDING] = {
            "user_id": user_id, "account": account, "date": as_of, "amount": amount,
        }
        return ChatReply(
            decision.message + " Vui lòng nhập số dư bằng USD.", {"type": "none"}, decision,
        )
    session.pop(_PENDING, None)
    if decision.status != "ok":
        return ChatReply(decision.message, {"type": "none"}, decision)

    dates = raw["forecast_dates"]
    scenarios = raw["scenarios"]
    for name in ("no_payment", "with_payment"):
        if len(scenarios[name]["projected_eod_balance_usd"]) != 7:
            raise ValueError("Expected seven projected balances")
    if len(dates) != 7:
        raise ValueError("Expected seven forecast dates")
    widget = {"type": "risk", "riskData": {
        "action": decision.action, "currency": raw["currency"], "forecast_dates": dates,
        "scenarios": {name: {
            "projected_eod_balance_usd": scenarios[name]["projected_eod_balance_usd"],
            "prob_any_eod_negative_7d": scenarios[name]["prob_any_eod_negative_7d"],
        } for name in ("no_payment", "with_payment")},
    }}
    reply = decision.message
    if decision.action in ("caution", "avoid"):
        def evaluate(candidate: float) -> dict:
            return assess(account, as_of, candidate, balance)

        search = find_max_affordable_amount(
            evaluate, policy, requested_amount_usd=amount,
        )
        if search.get("found"):
            prefix = "Khoản lớn nhất đã thử và đạt" if search.get("exhausted") else "Khoản tối đa"
            amount_text = _format_number(search["amountUsd"], money=True)
            reply += f" {prefix} là {amount_text} USD. "
            reply += search["recommendation"]["message"]
    return ChatReply(reply, widget, decision)
