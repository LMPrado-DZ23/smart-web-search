"""Content filtering — spam detection, domain blocking, and URL deduplication."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from searchlight.search.base import SearchResult

logger = logging.getLogger("searchlight.processing.filter")

DEFAULT_BLOCKED_DOMAINS: list[str] = []
MIN_SNIPPET_LENGTH = 20
MAX_SAME_DOMAIN = 2


def filter_results(
    results: list[SearchResult],
    blocked_domains: list[str] | None = None,
    min_snippet_length: int = MIN_SNIPPET_LENGTH,
) -> list[SearchResult]:
    """Filter out low-quality search results."""
    blocked = set(DEFAULT_BLOCKED_DOMAINS) | set(blocked_domains or [])
    filtered = []

    for r in results:
        domain = _extract_domain(r.url)
        if domain in blocked:
            continue
        if len(r.snippet.strip()) < min_snippet_length:
            continue
        filtered.append(r)

    return filtered


def deduplicate(results: list[SearchResult]) -> list[SearchResult]:
    """Deduplicate results by URL and limit same-domain results to 2."""
    seen_urls: set[str] = set()
    domain_counts: dict[str, int] = {}
    deduped: list[SearchResult] = []

    for r in results:
        if r.url in seen_urls:
            continue
        domain = _extract_domain(r.url)
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        if domain_counts[domain] > MAX_SAME_DOMAIN:
            continue
        seen_urls.add(r.url)
        deduped.append(r)

    return deduped


def _extract_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""
