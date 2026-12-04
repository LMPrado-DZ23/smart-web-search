"""Single post-processing pipeline shared by the MCP server and ablations.

Order is fixed: deduplicate → filter → rerank (optional) → quality boost
(optional) → rank renumbering. Keeping it in one function means the benchmark,
the server and the ablation harness cannot silently diverge.
"""

from __future__ import annotations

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


DEFAULT_OPTIONS = PipelineOptions()


def postprocess(
    query: str,
    results: list[SearchResult],
    *,
    limit: int | None = None,
    matched_categories: list[str] | None = None,
    options: PipelineOptions = DEFAULT_OPTIONS,
) -> list[SearchResult]:
    """Apply the common post-processing pipeline and renumber ranks."""
    processed = list(results)

    if options.deduplicate:
        processed = deduplicate(processed)
    if options.filter:
        processed = filter_results(processed)
    if options.rerank:
        processed = rerank_results(query, processed, limit=limit or len(processed))

    if options.boost:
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
