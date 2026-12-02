"""Payment intent and denomination checks."""

import unicodedata

import pytest

from decision_ai.intent import parse_payment_question


@pytest.mark.parametrize("message", [
    "Phân tích chi tiêu tháng này", "Có giao dịch nào bất thường không?",
    "Đặt hạn mức ăn uống 3 triệu giúp tôi", "Gợi ý cách tiết kiệm tháng tới",
])
def test_quick_prompts_are_other(message):
    assert parse_payment_question(message).intent == "other"


@pytest.mark.parametrize(("message", "amount"), [
    ("Nếu chi 500 USD hôm nay thì tuần tới tôi có thiếu tiền không?", 500),
    ("chi 500$ có sao không", 500),
    ("thanh toán 1,250.50 USD", 1250.5),
    ("thanh toán 1.250,50 USD", 1250.5),
    ("chi 1.250 USD", 1250),
    ("chi 1,250 USD", 1250),
    ("chi tiêu 500 USD có thiếu tiền không", 500),
    ("I want to pay 300 usd", 300),
    ("chi 500 đô có sao không", 500),
    ("chi 500 đô la thì có thiếu tiền không", 500),
    ("chi 500 ĐÔ LA", 500),
    ("chi 500 dollar", 500),
    ("chi 500 DOLLARS", 500),
    ("pay USD 500", 500),
    (unicodedata.normalize("NFD", "chi 500 đô có sao không"), 500),
])
def test_usd(message, amount):
    result = parse_payment_question(message)
    assert result.intent == "payment_risk"
    assert result.amount_usd == amount and result.clarification is None


@pytest.mark.parametrize("message", [
    "Tôi muốn chi", "chi 500", "chi 500 nghìn", "chi 500k", "chi 3 triệu",
    "chi 500 VND", "chi 500 đ", "chi 500 USD hay 200 USD", "chi -10 USD",
    "chi 500 USD VND", "chi 500 đông", "chi 500 đồ",
    "chi 500 đôlao",
    "chi 1.250", "chi 1,250", "chi 1,25,000 USD", "chi 1.23.45 USD",
])
def test_clarification(message):
    result = parse_payment_question(message)
    assert result.intent == "payment_risk"
    assert result.amount_usd is None and result.clarification


@pytest.mark.parametrize(("message", "expected"), [
    ("Tôi muốn chi", "Bạn muốn đánh giá khoản chi bao nhiêu USD?"),
    ("chi 500", "Vui lòng cho biết lại số tiền bằng USD."),
    ("chi 500 nghìn", "Đánh giá rủi ro chỉ hỗ trợ USD. Vui lòng cho biết số tiền bằng USD."),
    ("trả 500k", "Đánh giá rủi ro chỉ hỗ trợ USD. Vui lòng cho biết số tiền bằng USD."),
    ("chi 500 USD và 300 USD", "Bạn muốn đánh giá một khoản tiền nào? "
     "Vui lòng chọn một khoản bằng USD."),
    ("chi 500 USD VND", "Bạn muốn đánh giá một khoản tiền nào? "
     "Vui lòng chọn một khoản bằng USD."),
])
def test_exact_clarification_by_case(message, expected):
    result = parse_payment_question(message)
    assert result.intent == "payment_risk"
    assert result.amount_usd is None
    assert result.clarification == expected
