"""Single post-processing pipeline shared by the MCP server and ablations.

Order is fixed: deduplicate → filter → rerank (optional) → quality boost
(optional) → rank renumbering. Keeping it in one function means the benchmark,
the server and the ablation harness cannot silently diverge.

Documentation lookups get a narrower policy because official docs legitimately
return several pages from the same domain and their titles rarely repeat the
query words, which is exactly where a term-overlap rerank and a hard two-per-
domain cap lose relevant results (findings S10/S11, see docs/EXECUTION_STATE.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from searchlight.processing.filter import deduplicate, filter_results
from searchlight.processing.ranking import rerank_results
from searchlight.search.base import SearchResult


@dataclass(frozen=True)
class PipelineOptions:
    """Toggle each post-processing stage for ablation runs."""

    deduplicate: bool = True
    filter: bool = True
    rerank: bool = True
    boost: bool = True
    max_per_domain: int = 2


DEFAULT_OPTIONS = PipelineOptions()
# Public documentation engines frequently return short but authoritative
# snippets (for example a one-line API signature).  Dropping those before
# ranking hurts official-doc lookup more than it removes spam, especially
# after the query has already received an explicit quality-site hint.
DOC_OPTIONS = PipelineOptions(filter=False, rerank=False, max_per_domain=10)

DOC_INTENT_TERMS = frozenset(
    {
        "api",
        "doc",
        "docs",
        "documentation",
        "handbook",
        "manual",
        "reference",
        "rfc",
        "spec",
        "specification",
    }
)


def looks_like_doc_lookup(query: str) -> bool:
    """Return True when the query asks for documentation/reference material."""
    tokens = re.findall(r"[\w\u00C0-\uFFFF]+", query.lower())
    return any(token in DOC_INTENT_TERMS for token in tokens)


def options_for(query: str) -> PipelineOptions:
    """Pick the post-processing policy for a query's intent."""
    return DOC_OPTIONS if looks_like_doc_lookup(query) else DEFAULT_OPTIONS


def postprocess(
    query: str,
    results: list[SearchResult],
    *,
    limit: int | None = None,
    matched_categories: list[str] | None = None,
    options: PipelineOptions | None = None,
) -> list[SearchResult]:
    """Apply the common post-processing pipeline and renumber ranks.

    ``options=None`` applies the intent policy from :func:`options_for`; pass
    explicit options to force a variant (ablation).
    """
    resolved = options_for(query) if options is None else options
    processed = list(results)

    if resolved.deduplicate:
        processed = deduplicate(processed, max_per_domain=resolved.max_per_domain)
    if resolved.filter:
        processed = filter_results(processed)
    if resolved.rerank:
        processed = rerank_results(query, processed, limit=limit or len(processed))

    if resolved.boost:
        categories = matched_categories
        if categories is None:
            from searchlight.sites_library import enhance_query

            _, categories = enhance_query(query)
        if categories:
            from searchlight.sites_library import boost_results

            processed = boost_results(processed, categories)

    for position, result in enumerate(processed, start=1):
        result.rank = position

    return processed[:limit] if limit else processed
