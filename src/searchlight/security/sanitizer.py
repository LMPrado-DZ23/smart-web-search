"""Query sanitizer — detect and redact sensitive information in search queries."""

from __future__ import annotations

import re

MAX_QUERY_LENGTH = 500

# Simplified to 5 core patterns
SECRET_PATTERNS = [
    (re.compile(r"(AKIA[0-9A-Z]{16})"), "[REDACTED_AWS_KEY]"),
    (re.compile(r"(ghp_[A-Za-z0-9]{36})"), "[REDACTED_GITHUB_TOKEN]"),
    (re.compile(r"(sk-[A-Za-z0-9]{48})"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=?", re.IGNORECASE), "[REDACTED_BEARER]"),
    (re.compile(r"(?:password|passwd|pwd)\s*[:=]\s*['\"]?([^\s'\"]{8,})", re.IGNORECASE), "[REDACTED_PASSWORD]"),
]


def sanitize_query(query: str) -> tuple[str, bool]:
    """Remove sensitive information from a search query.

    Returns (sanitized_query, was_truncated).
    """
    sanitized = query

    # Apply secret patterns
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)

    # Length limit
    if len(sanitized) > MAX_QUERY_LENGTH:
        sanitized = sanitized[:MAX_QUERY_LENGTH]
        return sanitized, True

    return sanitized, False


def detect_secrets(query: str) -> list[str]:
    """Detect potential secrets in a query. Returns list of secret type labels found."""
    found = []
    for pattern, replacement in SECRET_PATTERNS:
        if pattern.search(query):
            label = replacement.strip("[]").replace("REDACTED_", "")
            if label and label not in found:
                found.append(label)
    return found
