"""Responsible AI input validation, filename sanitization, and PII/secret redaction for DocRAG."""

from pathlib import Path
import re

from backend.config import BLOCKED_PATTERNS, MAX_QUESTION_CHARS

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_RE = re.compile(r"\b(?:\d{4}[ -]?){3}\d{1,4}\b|\b\d{13,16}\b")
_SECRET_RE = re.compile(
    r"\b(?:sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9_-]{16,}|AIza[A-Za-z0-9_-]{20,}|AQ\.[A-Za-z0-9_-]{20,})\b"
)
_BEARER_RE = re.compile(r"\bBearer\s+[a-z0-9._-]{16,}\b", re.IGNORECASE)

_REDACTION_RULES: tuple[tuple[re.Pattern[str], str], ...] = (
    (_SSN_RE, "[REDACTED-SSN]"),
    (_SECRET_RE, "[REDACTED-SECRET]"),
    (_BEARER_RE, "Bearer [REDACTED-TOKEN]"),
)


def _passes_luhn(digits: str) -> bool:
    """Return True if a digit string passes the Luhn payment-card checksum."""
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        num = int(ch)
        if idx % 2 == 1:
            num *= 2
            if num > 9:
                num -= 9
        total += num
    return total % 10 == 0


def _mask_card_match(match: re.Match[str]) -> str:
    raw = match.group(0)
    digits = "".join(ch for ch in raw if ch.isdigit())
    if 13 <= len(digits) <= 16 and _passes_luhn(digits):
        return "[REDACTED-CARD]"
    return raw


def sanitize_filename(filename: str, max_len: int = 120) -> str:
    """Strip directory paths and unsafe control characters from an uploaded filename."""
    base = Path(filename.replace("\x00", "")).name.strip()
    cleaned = re.sub(r"[^\w.\- ]+", "_", base).strip(" .")
    return (cleaned[:max_len] or "uploaded_document.txt")


def validate_question(question: str) -> str | None:
    """Validate user question type, length, and Responsible AI safety rules."""
    if not isinstance(question, str) or not question.strip():
        return "Please enter a question."
    text = question.strip()
    if len(text) > MAX_QUESTION_CHARS:
        return f"Question too long (max {MAX_QUESTION_CHARS:,} chars)."
    if any(pattern.search(text) for pattern in BLOCKED_PATTERNS):
        return (
            "Please keep questions respectful and safe. "
            "Harmful, hateful, or privacy-violating requests are not allowed."
        )
    return None


def redact_sensitive_text(text: str) -> str:
    """Mask high-risk PII (SSNs, Luhn-valid payment cards) and leaked API tokens."""
    if not text:
        return ""
    masked = text
    for pattern, replacement in _REDACTION_RULES:
        masked = pattern.sub(replacement, masked)
    return _CARD_RE.sub(_mask_card_match, masked)
