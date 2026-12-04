import asyncio

import pytest

from searchlight.search.base import SearchError
from searchlight.search.resilience import (
    CircuitBreaker,
    RequestPacer,
    ResilienceHistory,
    ResilienceMetrics,
)


class _GoogleResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


class _GoogleClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.response


def test_circuit_opens_after_threshold(monkeypatch):
    clock = iter([100.0, 100.0, 100.0, 100.0])
    monkeypatch.setattr("searchlight.search.resilience.time.monotonic", lambda: next(clock))
    circuit = CircuitBreaker(failure_threshold=2, recovery_seconds=60)
    circuit.record_failure()
    assert circuit.is_open is False
    circuit.record_failure()
    assert circuit.is_open is True


def test_circuit_recovers_after_window(monkeypatch):
    now = {"value": 100.0}
    monkeypatch.setattr("searchlight.search.resilience.time.monotonic", lambda: now["value"])
    circuit = CircuitBreaker(failure_threshold=1, recovery_seconds=10)
    circuit.record_failure()
    assert circuit.is_open is True
    now["value"] = 111.0
    assert circuit.is_open is False


def test_request_pacer_does_not_sleep_when_idle():
    asyncio.run(RequestPacer(min_interval_seconds=0).wait())


def test_google_cse_is_optional_in_auto_chain(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend()
    backend._reachability_cache = {name: True for name in backend._ENGINE_ENDPOINTS}
    monkeypatch.delenv("GOOGLE_CSE_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_CSE_CX", raising=False)
    assert "google_cse" not in [name for name, _ in backend._build_failover_chain("public docs")]


def test_google_cse_can_be_selected_when_configured(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend(preferred_backend="google_cse")
    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "test-key")
    monkeypatch.setenv("GOOGLE_CSE_CX", "test-cx")
    chain = backend._build_failover_chain("public docs")
    assert [name for name, _ in chain] == ["google_cse"]


@pytest.mark.asyncio
async def test_google_cse_uses_official_json_payload(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend(preferred_backend="google_cse")
    client = _GoogleClient(_GoogleResponse({
        "items": [
            {"title": "Official result", "link": "https://example.com/docs", "snippet": "A snippet"},
            {"title": "Ignored without link"},
        ]
    }))
    monkeypatch.setenv("GOOGLE_CSE_API_KEY", "test-key")
    monkeypatch.setenv("GOOGLE_CSE_CX", "test-cx")

    async def fake_get_client():
        return client

    monkeypatch.setattr(backend, "_get_client", fake_get_client)
    results = await backend._invoke_engine(
        backend._search_google_cse,
        "mcp search",
        20,
        None,
        "week",
    )

    assert results == [{
        "title": "Official result",
        "url": "https://example.com/docs",
        "snippet": "A snippet",
    }]
    assert client.calls == [(
        "https://www.googleapis.com/customsearch/v1",
        {
            "params": {
                "key": "test-key",
                "cx": "test-cx",
                "q": "mcp search",
                "num": 10,
                "dateRestrict": "w1",
            },
            "headers": {"Accept-Language": "en-US,en;q=0.9"},
        },
    )]


@pytest.mark.asyncio
async def test_searxng_parses_official_json_shape(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend(preferred_backend="searxng")
    client = _GoogleClient(_GoogleResponse({
        "results": [{
            "title": "Docs",
            "url": "https://docs.example",
            "content": "A result",
            "publishedDate": "2026-01-01",
        }]
    }))
    monkeypatch.setenv("SEARXNG_URL", "http://localhost:8080")

    async def fake_get_client():
        return client

    monkeypatch.setattr(backend, "_get_client", fake_get_client)
    results = await backend._invoke_engine(backend._search_searxng, "docs", 5, "pt-BR", "week")
    assert results == [{
        "title": "Docs",
        "url": "https://docs.example",
        "snippet": "A result",
        "date": "2026-01-01",
    }]
    assert client.calls[0][0] == "http://localhost:8080/search"
    assert client.calls[0][1]["params"]["language"] == "pt-br"
    assert client.calls[0][1]["params"]["time_range"] == "week"


@pytest.mark.asyncio
async def test_searxng_onion_category_is_explicit(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend(preferred_backend="searxng")
    client = _GoogleClient(_GoogleResponse({
        "results": [{"title": "Public onion index", "url": "http://example.onion/", "content": "public"}],
    }))
    monkeypatch.setenv("SEARXNG_URL", "http://localhost:8080")

    async def fake_get_client():
        return client

    monkeypatch.setattr(backend, "_get_client", fake_get_client)
    results = await backend.search_onion("public index", max_results=2, language="en-US")
    assert results[0].source == "native:searxng:onions"
    assert client.calls[0][1]["params"]["categories"] == "onions"


@pytest.mark.asyncio
async def test_federated_search_enforces_global_deadline(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend()
    backend.TOTAL_TIMEOUT = 0.02
    backend.SINGLE_ENGINE_TIMEOUT = 1
    cancelled = []

    async def fake_probe():
        return {name: True for name in backend._ENGINE_ENDPOINTS}

    async def slow_engine(_query, _max_results):
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    monkeypatch.setattr(backend, "_probe_reachability", fake_probe)
    monkeypatch.setattr(
        backend,
        "_build_failover_chain",
        lambda _query, **_kwargs: [("engine-a", slow_engine), ("engine-b", slow_engine)],
    )

    with pytest.raises(SearchError, match="total timeout"):
        await backend.federated_search("slow query", max_results=3)
    assert cancelled


@pytest.mark.asyncio
async def test_federation_bounds_concurrency(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend()
    backend.TOTAL_TIMEOUT = 1
    backend.SINGLE_ENGINE_TIMEOUT = 0.2
    backend.MAX_CONCURRENCY = 2
    active = 0
    peak = 0

    async def fake_probe():
        return {name: True for name in backend._ENGINE_ENDPOINTS}

    async def slow_engine(_query, _max_results):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.01)
            return []
        finally:
            active -= 1

    monkeypatch.setattr(backend, "_probe_reachability", fake_probe)
    monkeypatch.setattr(
        backend,
        "_build_failover_chain",
        lambda _query, **_kwargs: [(f"engine-{index}", slow_engine) for index in range(8)],
    )
    with pytest.raises(SearchError, match="failed or returned no results"):
        await backend.federated_search("bounded query", max_results=3)
    assert peak <= 2


@pytest.mark.asyncio
async def test_circuit_breaker_skips_repeated_failing_engine(monkeypatch):
    from searchlight.search.native import NativeBackend

    backend = NativeBackend(preferred_backend="bing")
    backend._reachability_cache = {name: True for name in backend._ENGINE_ENDPOINTS}
    backend._reachability_ts = 1e30
    backend._circuits["bing"].failure_threshold = 2
    calls = 0

    async def failing_engine(_query, _max_results):
        nonlocal calls
        calls += 1
        raise RuntimeError("injected upstream failure")

    monkeypatch.setattr(
        backend,
        "_build_failover_chain",
        lambda _query, **_kwargs: [("bing_intl", failing_engine)],
    )
    for _ in range(3):
        with pytest.raises(SearchError):
            await backend.search("failure query", max_results=3)
    assert calls == 2
    assert backend._circuits["bing"].is_open is True


def test_search_error_exposes_sanitized_kind():
    error = SearchError("upstream failed", ["bing (timeout)"], kind="timeout")
    assert error.kind == "timeout"
    assert error.retryable is True
    assert error.tried_backends == ["bing (timeout)"]


def test_resilience_metrics_are_sanitized_and_deterministic():
    metrics = ResilienceMetrics()
    metrics.record("attempt")
    metrics.record("timeout")
    metrics.record("attempt")
    assert metrics.snapshot() == {"attempt": 2, "timeout": 1}


@pytest.mark.asyncio
async def test_resilience_history_is_bounded_and_secret_free(tmp_path):
    history = ResilienceHistory()
    path = tmp_path / "metrics.jsonl"
    await history.append(str(path), {"attempt": 1, "failure": 0}, max_entries=2)
    await history.append(str(path), {"attempt": 2}, max_entries=2)
    await history.append(str(path), {"attempt": 3}, max_entries=2)

    entries = await history.read(str(path), limit=10)
    assert len(entries) == 2
    assert entries[-1]["resilience"] == {"attempt": 3}
    assert "query" not in path.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_resilience_history_can_be_disabled(tmp_path):
    history = ResilienceHistory()
    path = tmp_path / "disabled.jsonl"
    await history.append(str(path), {"attempt": 1}, max_entries=0)
    assert not path.exists()
