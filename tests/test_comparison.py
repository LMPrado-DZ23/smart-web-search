import json
import sys
from pathlib import Path

import pytest

from benchmarks.benchmark_compare import build_run_metadata, pairwise_comparisons, run_comparison
from benchmarks.comparison import (
    BenchmarkQuery,
    BraveAdapter,
    FirecrawlAdapter,
    GoogleCustomSearchAdapter,
    JinaAdapter,
    KagiAdapter,
    LinkupAdapter,
    ProviderResponse,
    SerpApiAdapter,
    TavilyAdapter,
    adapters,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    response_status,
    score_response,
    valid_plan_label,
)
from searchlight.search.base import SearchResult


def _results():
    return [
        SearchResult("official", "https://docs.python.org/3/library/asyncio.html", "", "test", 1),
        SearchResult("other", "https://example.com/asyncio", "", "test", 2),
    ]


def test_retrieval_metrics_use_relevant_domains():
    relevant = ("docs.python.org",)
    results = _results()
    assert precision_at_k(results, relevant, 1) == 1.0
    assert recall_at_k(results, relevant, 2) == 1.0
    assert ndcg_at_k(results, relevant, 2) == 1.0


def test_score_response_has_comparable_dimensions():
    case = BenchmarkQuery("q", "en", "query", ("docs.python.org",))
    row = score_response(ProviderResponse("test", "ok", _results(), 12, 1, 2), case, 2)
    assert row["precision_at_k"] == 0.5
    assert row["recall_at_k"] == 1.0
    assert row["latency_ms"] == 12
    assert row["extracted_count"] == 1
    assert row["citation_count"] == 2


def test_public_query_dataset_is_versioned_and_nonempty():
    data = json.loads(Path("benchmarks/queries.json").read_text(encoding="utf-8"))
    assert len(data) >= 10
    assert {item["language"] for item in data} >= {"en", "pt", "es", "fr", "zh", "ja", "ar"}
    assert all(item["relevant_domains"] for item in data)


def test_provider_matrix_includes_verified_free_and_paid_candidates(monkeypatch):
    monkeypatch.delenv("SEARCHLIGHT_BENCHMARK_PROVIDERS", raising=False)
    names = {adapter.name for adapter in adapters()}
    assert {"searchlight", "parallel", "langsearch", "tinyfish", "keenable"} <= names
    assert {"serpapi", "jina", "linkup"} <= names
    assert "google-custom-search" in names
    assert "duckduckgo-instant-answer" in names


def test_run_metadata_is_reproducible_without_credentials(tmp_path, monkeypatch):
    dataset = tmp_path / "queries.json"
    dataset.write_text("[]", encoding="utf-8")
    monkeypatch.setenv("GITHUB_SHA", "test-commit")
    metadata = build_run_metadata(dataset, 5, None, 2)
    assert metadata["git_commit"] == "test-commit"
    assert len(metadata["dataset_sha256"]) == 64
    assert metadata["repeats"] == 2
    assert metadata["request_delay_seconds"] == "0"
    assert "API_KEY" not in json.dumps(metadata)


def test_dry_run_metadata_names_cost_and_plan_without_values(monkeypatch):
    from benchmarks import benchmark_compare

    monkeypatch.setenv("BENCHMARK_COST_TAVILY_USD_PER_QUERY", "0.01")
    monkeypatch.setenv("BENCHMARK_PLAN_TAVILY", "authorized-plan")
    adapter = next(item for item in benchmark_compare.adapters() if item.name == "tavily")
    metadata = benchmark_compare.dry_run_metadata(adapter)
    encoded = json.dumps(metadata)
    assert "authorized-plan" not in encoded
    assert "BENCHMARK_COST_TAVILY_USD_PER_QUERY" in encoded
    assert "BENCHMARK_PLAN_TAVILY" in encoded
    assert metadata["cost_configured"] is True
    assert metadata["plan_configured"] is True


def test_invalid_cost_is_not_serialized_as_a_comparable_value(monkeypatch):
    case = BenchmarkQuery("q", "en", "query", ("docs.python.org",))
    monkeypatch.setenv("BENCHMARK_COST_TEST_USD_PER_QUERY", "not-a-number")
    row = score_response(ProviderResponse("test", "ok", _results()), case, 2)
    assert row["estimated_cost_usd"] is None


def test_plan_placeholder_is_not_claimable():
    assert valid_plan_label("free") is True
    assert valid_plan_label("0") is False
    assert valid_plan_label("unknown") is False


@pytest.mark.asyncio
async def test_official_firecrawl_and_kagi_response_shapes(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, payload):
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            return FakeResponse(self.payload)

    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl")
    monkeypatch.setenv("KAGI_API_KEY", "test-kagi")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"data": {"web": [{"title": "F", "url": "https://firecrawl.dev", "markdown": "content"}]}}))
    firecrawl = await FirecrawlAdapter().search("query", 1)
    assert firecrawl.status == "ok"
    assert firecrawl.results[0].url == "https://firecrawl.dev"
    assert firecrawl.extracted_count == 1

    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"data": [{"t": "K", "url": "https://kagi.com", "snippet": "content"}]}))
    kagi = await KagiAdapter().search("query", 1)
    assert kagi.status == "ok"
    assert kagi.results[0].title == "K"

    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"data": {"search": [{"title": "K v1", "url": "https://kagi.com/v1", "snippet": "content"}]}}))
    kagi_v1 = await KagiAdapter().search("query", 1)
    assert kagi_v1.status == "ok"
    assert kagi_v1.results[0].title == "K v1"


@pytest.mark.asyncio
async def test_brave_official_web_response_shape(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"web": {"results": [{"title": "B", "url": "https://brave.com", "description": "snippet", "extra_snippets": ["more"]}]}}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, *args, **kwargs):
            assert kwargs["params"]["result_filter"] == "web"
            return FakeResponse()

    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-brave")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    brave = await BraveAdapter().search("query", 1)
    assert brave.status == "ok"
    assert brave.results[0].url == "https://brave.com"
    assert "more" in brave.results[0].snippet


@pytest.mark.asyncio
async def test_brave_uses_official_llm_context_when_web_is_empty(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self):
            self.calls = []

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            self.calls.append(url)
            if url.endswith("/web/search"):
                return FakeResponse({"web": {"results": []}})
            return FakeResponse({"grounding": {"generic": [{"title": "Context", "url": "https://brave.com/context", "snippets": ["grounded"]}]}})

    fake = FakeClient()
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "test-brave")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: fake)
    brave = await BraveAdapter().search("query", 1)
    assert brave.status == "ok"
    assert brave.results[0].url == "https://brave.com/context"
    assert brave.extracted_count == 1


@pytest.mark.asyncio
async def test_firecrawl_retries_rate_limit_with_retry_after(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self.headers = {"retry-after": "0"} if status_code == 429 else {}
            self.payload = payload

        def raise_for_status(self):
            if self.status_code == 429:
                request = httpx.Request("POST", "https://api.firecrawl.dev/v2/search")
                raise httpx.HTTPStatusError("limited", request=request, response=httpx.Response(429, request=request))

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self):
            self.calls = 0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def post(self, *args, **kwargs):
            self.calls += 1
            if self.calls == 1:
                return FakeResponse(429, {})
            return FakeResponse(200, {"data": [{"title": "F", "url": "https://firecrawl.dev", "markdown": "content"}]})

    import httpx

    fake = FakeClient()
    monkeypatch.setenv("FIRECRAWL_API_KEY", "test-firecrawl")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: fake)
    firecrawl = await FirecrawlAdapter().search("query", 1)
    assert firecrawl.status == "ok"
    assert fake.calls == 2


@pytest.mark.asyncio
async def test_official_serpapi_jina_and_linkup_response_shapes(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def __init__(self, payload):
            self.payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self.payload

    class FakeClient:
        def __init__(self, payload):
            self.payload = payload

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, *args, **kwargs):
            return FakeResponse(self.payload)

        async def post(self, *args, **kwargs):
            return FakeResponse(self.payload)

    monkeypatch.setenv("SERPAPI_API_KEY", "test-serpapi")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"organic_results": [{"title": "S", "link": "https://serpapi.com", "snippet": "snippet"}]}))
    serpapi = await SerpApiAdapter().search("query", 1)
    assert serpapi.status == "ok"
    assert serpapi.results[0].url == "https://serpapi.com"

    monkeypatch.setenv("JINA_API_KEY", "test-jina")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"data": {"results": [{"title": "J", "url": "https://jina.ai", "content": "content"}]}}))
    jina = await JinaAdapter().search("query", 1)
    assert jina.status == "ok"
    assert jina.results[0].title == "J"

    monkeypatch.setenv("LINKUP_API_KEY", "test-linkup")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient({"results": [{"name": "L", "url": "https://linkup.so", "content": "content"}]}))
    linkup = await LinkupAdapter().search("query", 1)
    assert linkup.status == "ok"
    assert linkup.results[0].title == "L"


@pytest.mark.asyncio
async def test_official_google_custom_search_response_shape(monkeypatch):
    from benchmarks import comparison

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"items": [{"title": "G", "link": "https://developers.google.com", "snippet": "snippet"}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def get(self, url, **kwargs):
            assert url == "https://www.googleapis.com/customsearch/v1"
            assert kwargs["params"]["cx"] == "test-cx"
            assert kwargs["params"]["num"] == 1
            return FakeResponse()

    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "test-google")
    monkeypatch.setenv("GOOGLE_CSE_CX", "test-cx")
    monkeypatch.setattr(comparison.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    google = await GoogleCustomSearchAdapter().search("query", 1)
    assert google.status == "ok"
    assert google.results[0].url == "https://developers.google.com"


def test_google_custom_search_requires_key_and_cx(monkeypatch):
    monkeypatch.delenv("GOOGLE_CSE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CSE_CX", raising=False)
    adapter = GoogleCustomSearchAdapter()
    assert adapter.configured() is False


@pytest.mark.asyncio
async def test_endpoint_without_required_key_is_blocked_by_auth(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    monkeypatch.setenv("BRAVE_SEARCH_ENDPOINT", "https://authorized.example/search")
    response = await BraveAdapter().search("query", 1)
    assert response.status == "blocked_by_auth"
    assert response.error == "set BRAVE_SEARCH_API_KEY"


def test_empty_optional_endpoint_uses_official_default(monkeypatch):
    monkeypatch.setenv("TAVILY_SEARCH_ENDPOINT", "")
    assert TavilyAdapter().endpoint("https://api.tavily.com/search") == "https://api.tavily.com/search"


def test_require_comparable_cli_fails_for_incomplete_matrix(tmp_path, monkeypatch):
    from benchmarks import benchmark_compare

    queries = tmp_path / "queries.json"
    queries.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(benchmark_compare, "adapters", list)
    monkeypatch.setattr(sys, "argv", ["benchmark_compare.py", "--queries", str(queries), "--require-comparable"])
    with pytest.raises(SystemExit, match="external matrix is incomplete"):
        benchmark_compare.main()


def test_http_failure_states_are_explicit():
    import httpx

    request = httpx.Request("GET", "https://example.test")
    assert response_status(httpx.HTTPStatusError("unauthorized", request=request, response=httpx.Response(401, request=request))) == "blocked_by_auth"
    assert response_status(httpx.HTTPStatusError("limited", request=request, response=httpx.Response(429, request=request))) == "rate_limited"
    assert response_status(httpx.HTTPStatusError("upstream", request=request, response=httpx.Response(503, request=request))) == "transient_error"


def test_pairwise_comparisons_use_common_query_repetitions():
    rows = [
        {"provider": "a", "query_id": "q1", "repeat": 1, "status": "ok", "precision_at_k": 1.0, "recall_at_k": 1.0, "ndcg_at_k": 1.0, "latency_ms": 20},
        {"provider": "b", "query_id": "q1", "repeat": 1, "status": "ok", "precision_at_k": 0.5, "recall_at_k": 0.5, "ndcg_at_k": 0.5, "latency_ms": 40},
        {"provider": "a", "query_id": "q2", "repeat": 1, "status": "ok", "precision_at_k": 0.0, "recall_at_k": 0.0, "ndcg_at_k": 0.0, "latency_ms": 30},
        {"provider": "b", "query_id": "q2", "repeat": 1, "status": "error", "precision_at_k": 0.0, "recall_at_k": 0.0, "ndcg_at_k": 0.0, "latency_ms": 0},
    ]
    report = pairwise_comparisons(rows)
    assert report[0]["common_rows"] == 1
    assert report[0]["metrics"]["ndcg_at_k"]["mean_delta_a_minus_b"] == 0.5
    assert report[0]["metrics"]["ndcg_at_k"]["bootstrap_ci95"] == [0.5, 0.5]


@pytest.mark.asyncio
async def test_leaderboard_does_not_claim_winner_with_one_provider(monkeypatch):
    from benchmarks import benchmark_compare

    class FakeAdapter:
        name = "fake"

        async def search(self, query, max_results):
            return ProviderResponse("fake", "ok", _results(), 10, 1, 2)

    monkeypatch.setattr(benchmark_compare, "adapters", lambda: [FakeAdapter()])
    report = await run_comparison(
        [BenchmarkQuery("q", "en", "query", ("docs.python.org",))],
        2,
    )
    assert report["winner_claimable"] is False
    assert report["leaderboard"][0]["provider"] == "fake"


@pytest.mark.asyncio
async def test_leaderboard_does_not_claim_winner_for_partial_dataset(monkeypatch):
    from benchmarks import benchmark_compare

    class FakeAdapter:
        def __init__(self, name):
            self.name = name

        async def search(self, query, max_results):
            return ProviderResponse(self.name, "ok", _results(), 10, 1, 2)

    monkeypatch.setattr(benchmark_compare, "adapters", lambda: [FakeAdapter("one"), FakeAdapter("two")])
    queries = [
        BenchmarkQuery("q1", "en", "query 1", ("docs.python.org",)),
        BenchmarkQuery("q2", "en", "query 2", ("docs.python.org",)),
    ]
    report = await run_comparison(queries, 2, limit=1)
    assert report["winner_claimable"] is False
    assert report["winner_reason"] == "requires full dataset, at least two complete providers, three or more repeats, explicit plans and per-query costs"


@pytest.mark.asyncio
async def test_winner_requires_explicit_plan_and_cost(monkeypatch):
    from benchmarks import benchmark_compare

    class FakeAdapter:
        def __init__(self, name):
            self.name = name

        async def search(self, query, max_results):
            return ProviderResponse(self.name, "ok", _results(), 10, 1, 2)

    monkeypatch.setattr(benchmark_compare, "adapters", lambda: [FakeAdapter("one"), FakeAdapter("two")])
    queries = [BenchmarkQuery("q", "en", "query", ("docs.python.org",))]
    report = await run_comparison(queries, 2)
    assert report["winner_claimable"] is False
    assert report["winner_blockers"] == ["one: incomplete_cost_metadata", "one: missing_plan_metadata", "two: incomplete_cost_metadata", "two: missing_plan_metadata"]

    monkeypatch.setenv("BENCHMARK_COST_ONE_USD_PER_QUERY", "0.01")
    monkeypatch.setenv("BENCHMARK_COST_TWO_USD_PER_QUERY", "0.02")
    monkeypatch.setenv("BENCHMARK_PLAN_ONE", "test-plan-one")
    monkeypatch.setenv("BENCHMARK_PLAN_TWO", "test-plan-two")
    report = await run_comparison(queries, 2, repeats=3)
    assert report["winner_claimable"] is True
    assert report["winner_blockers"] == []
    assert {item["provider"] for item in report["winner_candidates"]} == {"one", "two"}
