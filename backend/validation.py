"""Responsible AI input validation and PII redaction for DocRAG."""

import re

from backend.config import BLOCKED_PATTERNS, MAX_QUESTION_CHARS

_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,16}\b")


def validate_question(question: str) -> str | None:
    """Validate user question length and Responsible AI safety rules."""
    if len(question) > MAX_QUESTION_CHARS:
        return f"Question too long (max {MAX_QUESTION_CHARS} chars)."
    if any(pattern.search(question) for pattern in BLOCKED_PATTERNS):
        return "Please keep questions respectful and safe. Harmful, hateful, or privacy-violating requests are not allowed."
    return None


def redact_sensitive_text(text: str) -> str:
    """Mask common high-risk PII patterns (SSNs, payment card numbers) before sending context to LLM."""
    masked = _SSN_RE.sub("[REDACTED-SSN]", text)
    return _CARD_RE.sub("[REDACTED-CARD]", masked)
