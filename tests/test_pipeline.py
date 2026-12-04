"""Tests for the shared post-processing pipeline (F3)."""

from searchlight.processing.filter import deduplicate
from searchlight.processing.pipeline import (
    DEFAULT_OPTIONS,
    DOC_OPTIONS,
    PipelineOptions,
    looks_like_doc_lookup,
    options_for,
    postprocess,
)
from searchlight.search.base import SearchResult


def _result(url: str, title: str = "Python asyncio documentation", snippet: str = "Official asyncio docs for Python.") -> SearchResult:
    return SearchResult(title=title, url=url, snippet=snippet, source="test", rank=0)


class TestCanonicalDeduplication:
    def test_collapses_case_fragment_and_trailing_slash(self):
        results = [
            _result("https://Example.com/docs/"),
            _result("https://example.com/docs#install"),
            _result("https://example.com/docs?x=1"),
        ]
        deduped = deduplicate(results)
        assert len(deduped) <= 2
        assert len({r.url for r in deduped}) == len(deduped)
        # The query-string variant is a distinct page and must survive.
        assert any("x=1" in r.url for r in deduped)

    def test_same_domain_cap_still_applies(self):
        results = [_result(f"https://example.com/page-{index}") for index in range(5)]
        assert len(deduplicate(results)) == 2
        assert len(deduplicate(results, max_per_domain=4)) == 4


class TestPipeline:
    def test_full_pipeline_respects_limit_and_renumbers(self):
        results = [
            _result("https://random.example/a", title="unrelated", snippet="nothing useful here at all"),
            _result("https://docs.example/python", title="Python asyncio documentation", snippet="Official asyncio docs."),
        ]
        processed = postprocess(
            "Python asyncio documentation",
            results,
            limit=1,
            matched_categories=[],
            options=DEFAULT_OPTIONS,
        )
        assert len(processed) == 1
        assert processed[0].rank == 1
        assert "docs.example" in processed[0].url

    def test_filter_stage_removes_short_snippets(self):
        results = [
            _result("https://a.example/x", snippet="short"),
            _result("https://b.example/y", snippet="a long enough snippet to survive filtering"),
        ]
        processed = postprocess("query", results, matched_categories=[], options=PipelineOptions(rerank=False, boost=False))
        assert [r.url for r in processed] == ["https://b.example/y"]

    def test_rerank_can_be_disabled_for_ablation(self):
        results = [
            _result("https://first.example/a", title="unrelated", snippet="a long enough snippet here"),
            _result("https://second.example/b", title="Python asyncio documentation", snippet="a long enough snippet here"),
        ]
        original = postprocess(
            "Python asyncio documentation",
            results,
            matched_categories=[],
            options=PipelineOptions(rerank=False, boost=False),
        )
        assert [r.url for r in original] == ["https://first.example/a", "https://second.example/b"]

        reranked = postprocess(
            "Python asyncio documentation",
            results,
            matched_categories=[],
            options=DEFAULT_OPTIONS,
        )
        assert reranked[0].url == "https://second.example/b"


class TestIntentPolicy:
    def test_doc_queries_are_detected(self):
        assert looks_like_doc_lookup("Python asyncio official documentation") is True
        assert looks_like_doc_lookup("OpenAPI 3.1 specification") is True
        assert looks_like_doc_lookup("best time of year to visit Japan") is False

    def test_doc_policy_skips_rerank_and_relaxes_domain_cap(self):
        options = options_for("Kubernetes deployment documentation")
        assert options == DOC_OPTIONS
        assert options.filter is False
        assert options.rerank is False
        assert options.max_per_domain == 10
        assert options_for("best sourdough recipe") == DEFAULT_OPTIONS

    def test_doc_policy_keeps_short_authoritative_snippets(self):
        result = _result("https://docs.example/reference", snippet="API")
        processed = postprocess("Python API documentation", [result])
        assert [item.url for item in processed] == [result.url]
