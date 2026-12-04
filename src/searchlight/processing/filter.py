"""Content filtering — spam detection, domain blocking, and URL deduplication."""

from __future__ import annotations

import logging
from urllib.parse import urlparse

from searchlight.processing.ranking import canonical_url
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


def deduplicate(
    results: list[SearchResult],
    max_per_domain: int = MAX_SAME_DOMAIN,
) -> list[SearchResult]:
    """Deduplicate by canonical URL and cap results per domain.

    Canonicalization collapses case, default ports, trailing slashes and
    fragments, so the same page from two engines is counted once instead of
    leaking through as two results. ``max_per_domain`` is configurable because
    documentation lookups legitimately return several pages from one official
    domain.
    """
    seen_urls: set[str] = set()
    domain_counts: dict[str, int] = {}
    deduped: list[SearchResult] = []

    for r in results:
        key = canonical_url(r.url)
        if not key or key in seen_urls:
            continue
        domain = _extract_domain(r.url)
        domain_counts[domain] = domain_counts.get(domain, 0) + 1
        if domain_counts[domain] > max_per_domain:
            continue
        seen_urls.add(key)
        deduped.append(r)

    return deduped


def _extract_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.lower()
    except Exception:
        return ""
