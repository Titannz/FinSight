"""Build deterministic Vietnamese explanations from recorded decisions."""

from .decision import _format_number

_LABELS = {
    "min_buffer_usd": "số dư cuối ngày thấp nhất theo phân vị thứ năm",
    "max_risk_pct": "xác suất có ngày âm sau thanh toán",
    "savings_target_usd": "số dư ngay sau thanh toán",
}


def _exact(value, *, percent=False):
    # Preserve inputs with more than two decimal places rather than rounding goal values.
    from decimal import Decimal
    decimal = Decimal(str(value))
    if decimal.as_tuple().exponent < -2:
        rendered = format(decimal, ",f").rstrip("0").rstrip(".")
        rendered = rendered.translate(str.maketrans(",.", ".,"))
        return rendered.replace("-", "−") + ("%" if percent else " USD")
    return _format_number(value, money=not percent) + ("%" if percent else " USD")


def explain(recommendation, goal_results, conflicts):
    """Combine the recommendation and goal comparisons without estimating risk."""
    sentences = [recommendation.message]
    for result in goal_results:
        name = result["goal"]
        percent = name == "max_risk_pct"
        engine = _exact(result["engine_value"], percent=percent)
        target = _exact(result["goal_value"], percent=percent)
        status = "đạt" if result["satisfied"] else "chưa đạt"
        sentences.append(
            f"Mục tiêu do bạn đặt về {_LABELS[name]} là {target}; "
            f"giá trị engine là {engine}, {status}."
        )
    for conflict in conflicts:
        if conflict["type"] == "stricter_risk_tolerance":
            goal = _exact(conflict["goal_value"], percent=True)
            policy = _exact(conflict["policy_value"], percent=True)
            sentences.append(
                f"Mức rủi ro tối đa bạn đặt là {goal}, chặt hơn ngưỡng chính sách {policy}."
            )
        else:
            sentences.append(
                "Khuyến nghị chính sách cho phép chi, nhưng mục tiêu của bạn chưa đạt."
            )
    return " ".join(sentences)
