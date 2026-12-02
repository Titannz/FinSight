"""Recognize payment questions and extract an explicitly denominated USD amount."""

import math
import re
import unicodedata
from dataclasses import dataclass

_NUMBER = r"(?<![\w.,-])(?:\d{1,3}(?:,\d{3})+(?:\.\d{1,2})?|\d+(?:\.\d{1,2})?)(?![\w.,])"
_NUMBERS = re.compile(r"(?<![\w])[-+]?\d[\d.,]*(?:\s*(?:nghìn|ngàn|triệu|tỷ|k|vnd|vnđ|đ))?", re.I)
_USD_WORD = r"(?:usd|đô(?:\s+la)?|dollars?)\b"
_USD = re.compile(
    rf"(?:(?:\$|\b{_USD_WORD})\s*(?P<prefix>{_NUMBER})"
    rf"|(?P<suffix>{_NUMBER})\s*(?:\$|{_USD_WORD}))",
    re.I,
)
_INTENT = re.compile(
    r"\b(?:chi|mua|trả|thanh toán|pay|spend|purchase)\b", re.I
)
_OTHER = re.compile(r"(?:chi tiêu|hạn mức|ngân sách|tiết kiệm|giao dịch)", re.I)
_CLARIFY = "Vui lòng cho biết một khoản tiền bằng USD để đánh giá."


@dataclass(frozen=True)
class ParsedQuestion:
    """Recognized intent, amount and any clarification to present."""

    intent: str
    amount_usd: float | None
    clarification: str | None


def _usd_amount(message: str, *, signed: bool = False) -> float | None:
    message = unicodedata.normalize("NFC", message)
    if re.search(r"\b(?:vnd|vnđ|nghìn|ngàn|triệu|tỷ)\b|\d\s*[kđ]\b", message, re.I):
        return None
    matches = list(_USD.finditer(message))
    if len(matches) != 1 or len(_NUMBERS.findall(message)) != 1:
        return None
    match = matches[0]
    if match.start() and message[match.start() - 1] in "-+":
        if not signed or message[match.start() - 1] != "-":
            return None
        sign = -1
    else:
        sign = 1
    value = sign * float((match.group("prefix") or match.group("suffix")).replace(",", ""))
    if not math.isfinite(value) or abs(value) >= 2**52 / 100:
        return None
    return value


def parse_payment_question(message: str) -> ParsedQuestion:
    """Identify a payment question without converting other currencies."""
    message = unicodedata.normalize("NFC", message)
    if not _INTENT.search(message) or _OTHER.search(message):
        return ParsedQuestion("other", None, None)
    amount = _usd_amount(message)
    return ParsedQuestion("payment_risk", amount, _CLARIFY if amount is None else None)
