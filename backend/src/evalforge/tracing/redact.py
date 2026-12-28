"""Removes secrets and personal details. Pattern matching is a safety net, not a guarantee."""

import re
from collections.abc import Set
from typing import Any

_SECRET_FIELD = re.compile(
    r"api[_-]?key|passw(or)?d|secret|authorization|credential|private[_-]?key|cookie"
    r"|(^|[_-])token$|(access|refresh|auth|id)[_-]?token",
    re.IGNORECASE,
)
_SECRET_TEXT = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----"
    r"|\bBearer\s+\S+"
    r"|\bsk-[A-Za-z0-9_-]{16,}"
    r"|\bAIza[A-Za-z0-9_-]{30,}"
    r"|\bgh[pousr]_[A-Za-z0-9]{20,}"
    r"|\bAKIA[A-Z0-9]{16}\b"
    r"|\bef_[A-Za-z0-9_-]{20,}"
    r"|\beyJ[\w-]+\.[\w-]+\.[\w-]+"
    r"|\b(?:api[_-]?key|password|passwd|secret|access_token)\b[\"']?\s*[:=]\s*\S+",
    re.IGNORECASE | re.DOTALL,
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_PHONE = re.compile(
    r"(?<![\w+-])(?:(?:\+\d{1,3}[ .-]?)?(?:\(\d{3}\)|\d{3})[ .-]\d{3}[ .-]\d{4}|\+\d{8,15})(?![\w-])"
)


def _is_card(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _card(match: re.Match[str]) -> str:
    return "[REDACTED:card]" if _is_card(re.sub(r"\D", "", match[0])) else match[0]


def redact_text(text: str) -> str:
    text = _SECRET_TEXT.sub("[REDACTED:secret]", text)
    text = _EMAIL.sub("[REDACTED:email]", text)
    text = _CARD.sub(_card, text)
    return _PHONE.sub("[REDACTED:phone]", text)


def redact(value: Any, extra_fields: Set[str] = frozenset()) -> Any:
    """Return a redacted copy. `extra_fields` are lower-case field names to blank completely."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {
            redact_text(str(k)): "[REDACTED:field]"
            if _SECRET_FIELD.search(str(k)) or str(k).lower() in extra_fields
            else redact(v, extra_fields)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [redact(v, extra_fields) for v in value]
    return value
