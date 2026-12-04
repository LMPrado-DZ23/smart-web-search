"""Hermetic tests for optional licensed provider adapters."""

import pytest

from searchlight.search.providers import ProviderBackend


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
        self.calls = []

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return FakeResponse(self.payload)


@pytest.mark.asyncio
async def test_tavily_adapter_normalizes_results_and_never_logs_key(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-secret")
    client = FakeClient({"results": [{"title": "T", "url": "https://example.com", "content": "C"}]})
    adapter = ProviderBackend(client)
    results = await adapter.search("tavily", "query", 3, language="pt-BR", time_range="week")
    assert results == [{"title": "T", "url": "https://example.com", "snippet": "C"}]
    method, url, kwargs = client.calls[0]
    assert method == "POST"
    assert url == "https://api.tavily.com/search"
    assert kwargs["json"]["country"] == "pt"
    assert "test-secret" not in repr(results)


@pytest.mark.asyncio
async def test_exa_adapter_normalizes_highlights(monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "test-secret")
    client = FakeClient({"results": [{"title": "E", "url": "https://exa.example", "highlights": ["one", "two"]}]})
    results = await ProviderBackend(client).search("exa", "query", 2)
    assert results[0]["snippet"] == "one two"
    assert client.calls[0][2]["headers"] == {"x-api-key": "test-secret"}


@pytest.mark.asyncio
async def test_serper_and_brave_are_optional(monkeypatch):
    monkeypatch.delenv("SERPER_API_KEY", raising=False)
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    assert ProviderBackend.configured("serper") is False
    assert ProviderBackend.configured("brave_api") is False
    with pytest.raises(RuntimeError, match="SERPER_API_KEY"):
        await ProviderBackend(FakeClient({})).search("serper", "query", 2)


@pytest.mark.asyncio
async def test_serpapi_adapter_normalizes_google_results_and_time_range(monkeypatch):
    monkeypatch.setenv("SERPAPI_API_KEY", "test-key")
    client = FakeClient({"organic_results": [{"title": "S", "link": "https://serp.example", "snippet": "S"}]})
    results = await ProviderBackend(client).search("serpapi", "query", 3, time_range="week")
    assert results == [{"title": "S", "url": "https://serp.example", "snippet": "S"}]
    method, url, kwargs = client.calls[0]
    assert method == "GET"
    assert url == "https://serpapi.com/search.json"
    assert kwargs["params"]["tbs"] == "qdr:w"
    assert "test-key" not in repr(results)


def test_billable_providers_require_explicit_auto_allowlist(monkeypatch):
    from searchlight.search.native import NativeBackend

    monkeypatch.setenv("TAVILY_API_KEY", "test-key")
    monkeypatch.delenv("SEARCHLIGHT_LICENSED_PROVIDERS", raising=False)
    backend = NativeBackend()
    assert "tavily" not in [name for name, _ in backend._build_failover_chain("query")]
    monkeypatch.setenv("SEARCHLIGHT_LICENSED_PROVIDERS", "tavily")
    assert "tavily" in [name for name, _ in backend._build_failover_chain("query")]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "env_key", "payload"),
    [
        ("jina", "JINA_API_KEY", {"data": [{"title": "J", "url": "https://jina.example", "content": "J"}]}),
        ("linkup", "LINKUP_API_KEY", {"results": [{"name": "L", "url": "https://linkup.example", "content": "L"}]}),
        ("kagi", "KAGI_API_KEY", {"data": {"search": [{"t": "K", "url": "https://kagi.example", "snippet": "K"}]}}),
        ("firecrawl", "FIRECRAWL_API_KEY", {"data": [{"title": "F", "url": "https://firecrawl.example", "markdown": "F"}]}),
        ("perplexity", "PERPLEXITY_API_KEY", {"citations": ["https://perplexity.example"], "choices": [{"message": {"content": "P"}}]}),
    ],
)
async def test_remaining_provider_adapters_normalize_results(monkeypatch, provider, env_key, payload):
    monkeypatch.setenv(env_key, "test-key")
    results = await ProviderBackend(FakeClient(payload)).search(provider, "query", 2)
    assert results and results[0]["url"].startswith("https://")
    assert "test-key" not in repr(results)


@pytest.mark.asyncio
async def test_parallel_and_configurable_endpoints_require_endpoint_for_generic(monkeypatch):
    monkeypatch.setenv("PARALLEL_API_KEY", "test-key")
    parallel = FakeClient({"results": [{"title": "P", "url": "https://parallel.example", "excerpt": "P"}]})
    results = await ProviderBackend(parallel).search("parallel", "query", 2)
    assert results[0]["title"] == "P"

    monkeypatch.setenv("LANGSEARCH_API_KEY", "test-key")
    monkeypatch.delenv("LANGSEARCH_SEARCH_ENDPOINT", raising=False)
    assert ProviderBackend.configured("langsearch") is False
    monkeypatch.setenv("LANGSEARCH_SEARCH_ENDPOINT", "https://provider.test/search")
    generic = FakeClient({"results": [{"title": "L", "url": "https://lang.example", "content": "L"}]})
    results = await ProviderBackend(generic).search("langsearch", "query", 2)
    assert results[0]["url"] == "https://lang.example"
