"""Tests for the pipeline ablation harness (F3)."""

import pytest

from benchmarks.ablation import is_relevant, precision_at_k, reciprocal_rank, run_ablation


class TestScoring:
    def test_relevance_matches_host_and_subdomain_only(self):
        domains = ["docs.python.org"]
        assert is_relevant("https://docs.python.org/3/library/asyncio.html", domains) is True
        assert is_relevant("https://www.docs.python.org/x", domains) is True
        assert is_relevant("https://evil-docs.python.org/x", domains) is False
        assert is_relevant("https://python.org.evil.example/x", domains) is False

    def test_precision_uses_fixed_denominator(self):
        domains = ["docs.python.org"]
        urls = ["https://docs.python.org/a", "https://other.example/b"]
        assert precision_at_k(urls, domains, 5) == pytest.approx(0.2)
        assert precision_at_k(urls[:1], domains, 5) == pytest.approx(0.2)
        assert precision_at_k([], domains, 5) == 0.0

    def test_reciprocal_rank(self):
        domains = ["docs.python.org"]
        urls = ["https://other.example/a", "https://docs.python.org/b"]
        assert reciprocal_rank(urls, domains) == pytest.approx(0.5)
        assert reciprocal_rank([], domains) == 0.0


@pytest.mark.asyncio
async def test_run_ablation_reports_each_variant():
    queries = [
        {
            "id": "q1",
            "category": "doc_lookup",
            "split": "holdout",
            "query": "Python asyncio documentation",
            "relevant_domains": ["docs.python.org"],
        }
    ]

    async def search(_query: str, _max_results: int):
        from searchlight.search.base import SearchResult

        return [
            SearchResult(
                title="Unrelated page",
                url="https://other.example/a",
                snippet="a long enough snippet to survive filtering",
                source="test",
                rank=0,
            ),
            SearchResult(
                title="Unrelated page",
                url="https://other.example/a#fragment",
                snippet="a long enough snippet to survive filtering",
                source="test",
                rank=0,
            ),
            SearchResult(
                title="Python asyncio documentation",
                url="https://docs.python.org/3/library/asyncio.html",
                snippet="official asyncio documentation for Python",
                source="test",
                rank=0,
            ),
        ]

    report = await run_ablation(queries, search)

    assert set(report["summary"]) == {"raw", "dedup", "dedup_filter", "full", "intent"}
    # Duplicate pages are collapsed before scoring, so "raw" cannot win by repetition.
    assert report["summary"]["raw"]["mean_results"] == 2
    assert report["summary"]["dedup"]["mean_results"] == 2
    # Rerank moves the relevant page to rank 1, so MRR improves without changing P@5.
    assert report["summary"]["full"]["mean_reciprocal_rank"] == 1.0
    assert report["summary"]["full"]["mean_precision_at_k"] == pytest.approx(0.2)
    assert report["rows"][0]["variants"]["full"]["returned"] == 2
    # The doc-intent policy skips the rerank, so the relevant page keeps its raw position.
    assert report["summary"]["intent"]["mean_reciprocal_rank"] == pytest.approx(0.5)
