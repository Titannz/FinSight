"""Vietnamese payment recommendations matching agents/decision.ts."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from typing import Any

from .contract import IMMEDIATE, INCREASE, MINIMUM_P05, PROBABILITY, parse_ai1_result


@dataclass(frozen=True)
class RiskPolicy:
    """PLACEHOLDER thresholds, pending team approval."""

    safe_increase_pp: float = 2
    caution_increase_pp: float = 10
    max_absolute_risk_pct: float = 10

    def validate(self) -> None:
        """Check the policy when an ok assessment needs a decision, as in TypeScript."""
        limits = (self.safe_increase_pp, self.caution_increase_pp, self.max_absolute_risk_pct)
        if (not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                    and 0 <= x <= 100 for x in limits)
                or self.safe_increase_pp > self.caution_increase_pp):
            raise ValueError("Expected 0 ≤ safe_increase_pp ≤ caution_increase_pp ≤ 100 "
                             "and 0 ≤ max_absolute_risk_pct ≤ 100")


DEFAULT_POLICY = RiskPolicy()


@dataclass
class Recommendation:
    """Decision, displayed figures, Vietnamese message and engine reasons."""

    status: str
    action: str | None
    figures: dict | None
    message: str
    reasons: list[dict[str, str]]


_LIMITATIONS = {
    "horizon_validated": "Kỳ dự báo này chưa được kiểm chứng.",
    "as_of_weekday_evaluated": "Thứ trong tuần của ngày đánh giá chưa được kiểm chứng chính thức.",
    "forecast_out_of_sample": "Quá trình huấn luyện hoặc chọn phương pháp dự báo đã dùng dữ liệu "
                              "sau ngày đánh giá.",
    "risk_residuals_precede_as_of": "Kho sai số mô phỏng có dữ liệu sau ngày đánh giá.",
}

_SEPARATORS = str.maketrans(",.", ".,")


def _format_number(value: float, *, percent: bool = False, money: bool = False) -> str:
    # Intl uses the shortest decimal representation and rounds ties away from zero.
    with localcontext(Context(rounding=ROUND_HALF_UP)):
        decimal = Decimal(str(value))
        if percent:
            decimal = decimal.scaleb(2)
        digits = format(decimal, ",.2f")
    if money:
        digits = digits.replace("-", "−")
    else:
        digits = digits.removesuffix("0")
    return digits.translate(_SEPARATORS) + ("%" if percent else "")


def recommend(result: object, policy: RiskPolicy = DEFAULT_POLICY) -> Recommendation:
    """Validate an engine response and compare the two scenarios when available."""
    parsed = parse_ai1_result(result)
    status, reasons = parsed["status"], parsed["reasons"]
    if status == "balance_unavailable":
        message = ("Vui lòng nhập số dư đã xác nhận tại cuối ngày đánh giá "
                   "để xem tác động của khoản chi.")
        return Recommendation(status, "need_balance", None, message, reasons)
    if status == "artifact_unavailable":
        message = ("Chưa thể đánh giá rủi ro đáng tin cậy tại ngày này vì quá trình huấn luyện, "
                   "chọn phương pháp dự báo hoặc hiệu chỉnh mô hình đã dùng dữ liệu sau ngày "
                   "đánh giá.")
        return Recommendation(status, None, None, message, reasons)
    if status == "insufficient_history":
        forecast = parsed["forecast"]
        days = format(forecast["required_history_days"], ",d").translate(_SEPARATORS)
        message = f"Chưa đủ lịch sử giao dịch để đánh giá khoản chi. Cần tối thiểu {days} ngày."
        return Recommendation(status, None, {"forecast": forecast}, message, reasons)
    return _recommend_ok(parsed, policy)


def _recommend_ok(parsed: dict[str, Any], policy: RiskPolicy) -> Recommendation:
    policy.validate()
    before = parsed["scenarios"]["no_payment"]
    after = parsed["scenarios"]["with_payment"]
    increase = parsed["risk_change"][INCREASE]
    if after[IMMEDIATE] or increase > policy.caution_increase_pp:
        action = "avoid"
    elif (increase > policy.safe_increase_pp
          or after[PROBABILITY] * 100 > policy.max_absolute_risk_pct):
        action = "caution"
    else:
        action = "proceed"

    before_risk = _format_number(before[PROBABILITY], percent=True)
    after_risk = _format_number(after[PROBABILITY], percent=True)
    if increase == 0 and before_risk == after_risk:
        comparison = f"giữ ở mức {after_risk} trong cả hai phương án"
    else:
        comparison = (f"tăng từ {before_risk} lên {after_risk}, "
                      f"tức {_format_number(increase)} điểm phần trăm")
    minimum = _format_number(after[MINIMUM_P05], money=True)
    sentences = [
        f"Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo {comparison}.",
        f"Khi thanh toán, phân vị thứ năm của số dư cuối ngày thấp nhất là {minimum} USD.",
    ]
    if after[IMMEDIATE]:
        sentences.append("Số dư sẽ âm ngay sau khi thanh toán.")
    flags = parsed["evaluation_flags"]
    sentences.extend(text for key, text in _LIMITATIONS.items() if not flags[key])
    figures = {
        "scenarios": {"no_payment": before, "with_payment": {
            PROBABILITY: after[PROBABILITY], MINIMUM_P05: after[MINIMUM_P05],
        }},
        "risk_change": parsed["risk_change"],
    }
    return Recommendation("ok", action, figures, " ".join(sentences), parsed["reasons"])
