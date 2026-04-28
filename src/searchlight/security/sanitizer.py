"""Query sanitizer — detect and redact sensitive information in search queries."""

from __future__ import annotations

import re

# Patterns for common secrets that might accidentally appear in search queries
SECRET_PATTERNS = [
    # AWS Access Key
    (re.compile(r"(AKIA[0-9A-Z]{16})"), "[REDACTED_AWS_KEY]"),
    # AWS Secret Key (base64-ish, 40 chars after known prefix)
    (re.compile(r"(?:aws_secret_access_key\s*=\s*)([A-Za-z0-9/+=]{40})"), "aws_secret_access_key=[REDACTED]"),
    # GitHub Personal Access Token
    (re.compile(r"(ghp_[A-Za-z0-9]{36})"), "[REDACTED_GITHUB_TOKEN]"),
    # GitHub OAuth Token
    (re.compile(r"(gho_[A-Za-z0-9]{36})"), "[REDACTED_GITHUB_OAUTH]"),
    # GitHub Fine-grained PAT
    (re.compile(r"(github_pat_[A-Za-z0-9_]{82})"), "[REDACTED_GITHUB_PAT]"),
    # OpenAI API Key
    (re.compile(r"(sk-[A-Za-z0-9]{20}T3BlbkFJ[A-Za-z0-9]{20})"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"(sk-[A-Za-z0-9]{48})", ), "[REDACTED_API_KEY]"),
    # Google API Key
    (re.compile(r"(AIza[0-9A-Za-z\-_]{35})", ), "[REDACTED_GOOGLE_KEY]"),
    # Slack Token
    (re.compile(r"(xox[baprs]-[0-9]{10,}-[A-Za-z0-9]+)"), "[REDACTED_SLACK_TOKEN]"),
    # Generic Bearer token in authorization headers
    (re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
    # Generic password patterns
    (re.compile(r"(?:password|passwd|pwd)\s*[:=]\s*['\"]?([^\s'\"]{8,})", re.IGNORECASE), "[REDACTED_PASSWORD]"),
]


def sanitize_query(query: str) -> str:
    """Remove sensitive information from a search query.

    Returns the sanitized query with secrets replaced by [REDACTED_*] markers.
    """
    sanitized = query
    for pattern, replacement in SECRET_PATTERNS:
        sanitized = pattern.sub(replacement if replacement.startswith("[") else replacement, sanitized)
    return sanitized


def detect_secrets(query: str) -> list[str]:
    """Detect potential secrets in a query. Returns list of secret type labels found."""
    found = []
    for pattern, replacement in SECRET_PATTERNS:
        if pattern.search(query):
            label = replacement.strip("[]").replace("REDACTED_", "").replace("REDACTED", "SECRET")
            if label and label not in found:
                found.append(label)
    return found
