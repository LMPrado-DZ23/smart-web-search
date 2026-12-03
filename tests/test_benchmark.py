import json

import pytest


@pytest.mark.asyncio
async def test_benchmark_handles_multilingual_queries(monkeypatch):
    from benchmarks import benchmark_search
    from searchlight.search.base import SearchResult

    async def fake_search(self, query, max_results=5):
        return [SearchResult("Result", "https://example.com", query, "test", 1)]

    monkeypatch.setattr(benchmark_search.NativeBackend, "federated_search", fake_search)
    report = await benchmark_search.run_benchmark(limit=2, max_results=2)
    assert report["success_rate"] == 1.0
    assert len(report["cases"]) == 2
    assert json.dumps(report, ensure_ascii=False)
