"""Contract, message and policy parity with agents/decision.ts."""

import json
from dataclasses import asdict
from pathlib import Path

import pytest

from decision_ai import RiskPolicy, parse_ai1_result, recommend

FIXTURES = Path(__file__).parent / "fixtures"
PROBABILITY = "prob_any_eod_negative_7d"
INCREASE = "prob_any_eod_negative_7d_increase_pp"
MINIMUM = "min_eod_balance_7d_p05_usd"
ARTIFACT_MESSAGE = (
    "Chưa thể đánh giá rủi ro đáng tin cậy tại ngày này vì quá trình huấn luyện, chọn phương pháp "
    "dự báo hoặc hiệu chỉnh mô hình đã dùng dữ liệu sau ngày đánh giá."
)


def read_fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_ok_fixture() -> None:
    raw = read_fixture("ok")
    assert asdict(recommend(raw)) == {
        "status": "ok", "action": "caution", "reasons": [],
        "message": (
            "Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo tăng từ 0,0% "
            "lên 6,3%, tức 6,3 điểm phần trăm. Khi thanh toán, phân vị thứ năm của số dư "
            "cuối ngày thấp nhất là −6,41 USD."
        ),
        "figures": {
            "scenarios": {"no_payment": {PROBABILITY: 0},
                          "with_payment": {PROBABILITY: 0.063, MINIMUM: -6.41}},
            "risk_change": {INCREASE: 6.3},
        },
    }
    assert recommend(raw) == recommend(parse_ai1_result(raw))


@pytest.mark.parametrize(("name", "action", "message", "figures"), [
    ("balance_unavailable", "need_balance", "Vui lòng nhập số dư đã xác nhận tại cuối ngày "
     "đánh giá để xem tác động của khoản chi.", None),
    ("insufficient_history", None, "Chưa đủ lịch sử giao dịch để đánh giá khoản chi. "
     "Cần tối thiểu 28 ngày.", {"forecast": {"required_history_days": 28}}),
    ("artifact_unavailable", None, ARTIFACT_MESSAGE, None),
    ("artifact_unavailable_partial_forecast", None, ARTIFACT_MESSAGE, None),
])
def test_missing_data(name, action, message, figures) -> None:
    raw = read_fixture(name)
    result = recommend(raw, RiskPolicy(max_absolute_risk_pct=-1))
    assert asdict(result) == {
        "status": raw["status"], "action": action, "message": message,
        "reasons": raw["reasons"], "figures": figures,
    }


@pytest.mark.parametrize(("increase", "probability", "immediate", "action"), [
    (2, 0.02, False, "proceed"), (2.01, 0.0201, False, "caution"),
    (10, 0.10, False, "caution"), (10.01, 0.1001, False, "avoid"),
    (1, 0.10, False, "proceed"), (1, 0.1001, False, "caution"),
    (0, 0, True, "avoid"),
])
def test_policy_boundaries(increase, probability, immediate, action) -> None:
    raw = read_fixture("ok")
    raw["risk_change"][INCREASE] = increase
    raw["scenarios"]["with_payment"].update({
        PROBABILITY: probability, "negative_immediately_after_decision": immediate,
    })
    result = recommend(raw)
    assert result.action == action
    assert ("Số dư sẽ âm ngay sau khi thanh toán." in result.message) == immediate


@pytest.mark.parametrize(("policy", "action"), [
    (RiskPolicy(7, 9, 10), "proceed"), (RiskPolicy(2, 9, 10), "caution"),
    (RiskPolicy(2, 5, 10), "avoid"),
])
def test_custom_policy(policy, action) -> None:
    assert recommend(read_fixture("ok"), policy).action == action


@pytest.mark.parametrize("policy", [
    RiskPolicy(-1, 10, 10), RiskPolicy(10, 9, 10), RiskPolicy(0, 101, 10),
    RiskPolicy(2, 10, -1), RiskPolicy(2, 10, 101), RiskPolicy(2, 10, float("nan")),
    RiskPolicy(float("inf"), 10, 10), RiskPolicy(2, True, 10),
])
def test_invalid_policy(policy) -> None:
    with pytest.raises(ValueError):
        recommend(read_fixture("ok"), policy)


def test_precision_grouping_and_half_ties() -> None:
    raw = read_fixture("ok")
    after = raw["scenarios"]["with_payment"]
    after.update({PROBABILITY: 0.0631, MINIMUM: -1234.56})
    raw["risk_change"][INCREASE] = 6.31
    assert recommend(raw).message == (
        "Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo tăng từ 0,0% "
        "lên 6,31%, tức 6,31 điểm phần trăm. Khi thanh toán, phân vị thứ năm của số dư "
        "cuối ngày thấp nhất là −1.234,56 USD."
    )
    after.update({PROBABILITY: 0.06315, MINIMUM: -1.005})
    message = recommend(raw).message
    assert "6,32%" in message and "−1,01 USD." in message


def test_unchanged_risk_and_warning_order() -> None:
    raw = read_fixture("ok")
    raw["scenarios"]["with_payment"][PROBABILITY] = 0
    raw["risk_change"][INCREASE] = 0
    raw["evaluation_flags"] = dict.fromkeys(raw["evaluation_flags"], False)
    assert recommend(raw).message == (
        "Theo mô phỏng, xác suất có ngày số dư cuối ngày âm trong tuần dự báo giữ ở mức 0,0% "
        "trong cả hai phương án. Khi thanh toán, phân vị thứ năm của số dư cuối ngày thấp nhất "
        "là −6,41 USD. Kỳ dự báo này chưa được kiểm chứng. Thứ trong tuần của ngày đánh giá "
        "chưa được kiểm chứng chính thức. Quá trình huấn luyện hoặc chọn phương pháp dự báo "
        "đã dùng dữ liệu sau ngày đánh giá. Kho sai số mô phỏng có dữ liệu sau ngày đánh giá."
    )


@pytest.mark.parametrize(("field", "value"), [
    ("status", []), ("currency", "VND"), ("reasons", None), ("reasons", [{"code": "x"}]),
    ("risk_change", {}), ("risk_change", {INCREASE: 101}), ("scenarios", None),
    ("opening_balance", {"value_usd": None}), ("payment", {"amount_usd": -1}),
    ("payment", {"amount_usd": True}), ("payment", {"amount_usd": float("nan")}),
    ("evaluation_flags", {"horizon_validated": 1}),
])
def test_malformed_result(field, value) -> None:
    with pytest.raises(ValueError):
        parse_ai1_result({**read_fixture("ok"), field: value})


@pytest.mark.parametrize("field", ["scenarios", "risk_change"])
def test_non_ok_requires_explicit_null(field) -> None:
    raw = read_fixture("artifact_unavailable")
    del raw[field]
    with pytest.raises(ValueError):
        parse_ai1_result(raw)


@pytest.mark.parametrize("days", [0, True, 2.5, 2**53])
def test_history_days_must_be_positive_safe_integer(days) -> None:
    raw = read_fixture("insufficient_history")
    raw["forecast"]["required_history_days"] = days
    with pytest.raises(ValueError):
        parse_ai1_result(raw)
