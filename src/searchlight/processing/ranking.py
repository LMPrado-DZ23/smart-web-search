"""Deterministic ranking helpers for federated web search."""

from __future__ import annotations

import re
from urllib.parse import urldefrag, urlsplit, urlunsplit

from searchlight.search.base import SearchResult


def canonical_url(url: str) -> str:
    """Normalize harmless URL differences for cross-engine deduplication."""
    parts = urlsplit(urldefrag(url)[0])
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError:
        # Preserve an unparsable authority rather than making unrelated URLs
        # collide; normal search-result URLs never take this branch.
        return urlunsplit((scheme, parts.netloc.lower(), parts.path.rstrip("/"), parts.query, ""))

    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    authority = host if port is None or default_port else f"{host}:{port}"
    return urlunsplit((scheme, authority, parts.path.rstrip("/"), parts.query, ""))


def rrf_fuse(result_sets: list[list[SearchResult]], *, k: int = 60, limit: int = 20) -> list[SearchResult]:
    """Fuse ranked result lists with Reciprocal Rank Fusion.

    The first occurrence supplies display metadata; all lists contribute score.
    Ties are resolved deterministically by the best observed rank and URL.
    """
    by_url: dict[str, SearchResult] = {}
    scores: dict[str, float] = {}
    best_rank: dict[str, int] = {}

    for results in result_sets:
        for position, result in enumerate(results, start=1):
            key = canonical_url(result.url)
            if not key:
                continue
            by_url.setdefault(key, result)
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + position)
            best_rank[key] = min(best_rank.get(key, position), position)

    ordered = sorted(
        by_url,
        key=lambda key: (-scores[key], best_rank[key], key),
    )[:limit]
    fused = []
    for rank, key in enumerate(ordered, start=1):
        result = by_url[key]
        result.rank = rank
        fused.append(result)
    return fused


def rerank_results(query: str, results: list[SearchResult], *, limit: int = 20) -> list[SearchResult]:
    """Apply a lightweight local relevance score and domain diversity.

    This is deliberately dependency-free: title matches matter most, snippets
    provide recall, and the third result from a domain receives a small penalty.
    """
    terms = {term for term in re.findall(r"[\w\u00C0-\uFFFF]+", query.lower()) if len(term) > 1}
    domain_counts: dict[str, int] = {}
    scored: list[tuple[float, int, str, SearchResult]] = []
    for position, result in enumerate(results):
        title_terms = set(re.findall(r"[\w\u00C0-\uFFFF]+", result.title.lower()))
        body_terms = set(re.findall(r"[\w\u00C0-\uFFFF]+", result.snippet.lower()))
        overlap = len(terms & title_terms) * 3 + len(terms & body_terms)
        domain = urlsplit(result.url).netloc.lower()
        seen = domain_counts.get(domain, 0)
        domain_counts[domain] = seen + 1
        score = overlap - (0.25 * seen) - (position * 0.001)
        scored.append((score, position, canonical_url(result.url), result))

    scored.sort(key=lambda item: (-item[0], item[1], item[2]))
    ranked = [item[3] for item in scored[:limit]]
    for rank, result in enumerate(ranked, start=1):
        result.rank = rank
    return ranked
