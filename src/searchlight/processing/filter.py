"""Content filtering — spam detection and domain blocking."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

logger = logging.getLogger("searchlight.processing.filter")

# Known low-quality / spam domains
DEFAULT_BLOCKED_DOMAINS = [
    "policies.oath.com",
    "legal.yahoo.com",
]

MIN_SNIPPET_LENGTH = 20


def filter_results(
    results: list,
    blocked_domains: list[str] | None = None,
    min_snippet_length: int = MIN_SNIPPET_LENGTH,
) -> list:
    """Filter out low-quality search results."""
    blocked = set(DEFAULT_BLOCKED_DOMAINS) | set(blocked_domains or [])
    filtered = []

    for r in results:
        # Skip blocked domains
        domain = _extract_domain(r.url)
        if domain in blocked:
            continue

        # Skip results with very short snippets (likely low quality)
        if len(r.snippet.strip()) < min_snippet_length:
            continue

        filtered.append(r)

    return filtered


def _extract_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""
