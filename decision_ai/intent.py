"""Recognize payment questions and extract an explicitly denominated USD amount."""

import math
import re
import unicodedata
from dataclasses import dataclass

_NUMBER = r"(?<![\w.,-])\d[\d.,]*(?![\w.,])"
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
_VND = re.compile(r"\b(?:vnd|vnđ|nghìn|ngàn|triệu|tỷ)\b|\d\s*[kđ]\b", re.I)
_USD_MARKER = re.compile(rf"\b{_USD_WORD}|\$", re.I)
_NO_AMOUNT = "Bạn muốn đánh giá khoản chi bao nhiêu USD?"
_UNCLEAR = "Vui lòng cho biết lại số tiền bằng USD."
_VND_MESSAGE = "Đánh giá rủi ro chỉ hỗ trợ USD. Vui lòng cho biết số tiền bằng USD."
_MULTIPLE = "Bạn muốn đánh giá một khoản tiền nào? Vui lòng chọn một khoản bằng USD."


@dataclass(frozen=True)
class ParsedQuestion:
    """Recognized intent, amount and any clarification to present."""

    intent: str
    amount_usd: float | None
    clarification: str | None


def _usd_amount(message: str, *, signed: bool = False) -> float | None:
    message = unicodedata.normalize("NFC", message)
    if _VND.search(message):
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
    token = match.group("prefix") or match.group("suffix")
    if "." in token and "," in token:
        decimal = "." if token.rfind(".") > token.rfind(",") else ","
        thousands = "," if decimal == "." else "."
        pattern = rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+{re.escape(decimal)}\d{{1,2}}"
        if not re.fullmatch(pattern, token):
            return None
        token = token.replace(thousands, "").replace(decimal, ".")
    elif "." in token or "," in token:
        separator = "." if "." in token else ","
        if re.fullmatch(rf"\d{{1,3}}(?:{re.escape(separator)}\d{{3}})+", token):
            token = token.replace(separator, "")
        elif re.fullmatch(rf"\d+{re.escape(separator)}\d{{1,2}}", token):
            token = token.replace(separator, ".")
        else:
            return None
    value = sign * float(token)
    if not math.isfinite(value) or abs(value) >= 2**52 / 100:
        return None
    return value


def parse_payment_question(message: str) -> ParsedQuestion:
    """Identify a payment question without converting other currencies."""
    message = unicodedata.normalize("NFC", message)
    if not _INTENT.search(message) or (_OTHER.search(message) and not _USD.search(message)):
        return ParsedQuestion("other", None, None)
    numbers = _NUMBERS.findall(message)
    vnd = bool(_VND.search(message))
    if len(numbers) > 1 or (vnd and _USD_MARKER.search(message)):
        return ParsedQuestion("payment_risk", None, _MULTIPLE)
    if vnd:
        return ParsedQuestion("payment_risk", None, _VND_MESSAGE)
    if not numbers:
        return ParsedQuestion("payment_risk", None, _NO_AMOUNT)
    amount = _usd_amount(message)
    return ParsedQuestion("payment_risk", amount, _UNCLEAR if amount is None else None)
