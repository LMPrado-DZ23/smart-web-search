import pytest

from searchlight.search.base import SearchResult


def test_research_query_expansion_is_bounded():
    from searchlight.server import _research_queries

    queries = _research_queries("Python and Rust vs Go", max_queries=10)
    assert len(queries) == 3
    assert queries[0] == "Python and Rust vs Go"
    assert all(len(query) <= 500 for query in queries)


@pytest.mark.asyncio
async def test_deep_research_preserves_partial_failures(monkeypatch):
    from searchlight import server

    async def fake_search_and_read(**kwargs):
        if kwargs["query"] != "Python and Rust":
            raise TimeoutError("simulated")
        return f"source for {kwargs['query']}\nhttps://example.com/source"

    monkeypatch.setattr(server, "web_search_and_read", fake_search_and_read)
    output = await server.deep_research("Python and Rust", max_queries=2)
    assert "Angle 1" in output
    assert "Angle 2" in output
    assert "Failed: TimeoutError" in output
    assert "https://example.com/source" in output


@pytest.mark.asyncio
async def test_onion_read_requires_opt_in(monkeypatch):
    from searchlight import server

    server._config = None
    output = await server.onion_read("http://exampleexampleexampleexampleexampleexampleexampleexample.onion")
    assert "disabled" in output.lower()


@pytest.mark.asyncio
async def test_structured_search_returns_stable_json(monkeypatch):
    import json

    from searchlight import server

    async def fake_search(**kwargs):
        return [SearchResult("Python", "https://docs.python.org", "Python documentation snippet", "test", 1)], "test", 4

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    payload = json.loads(await server.web_search_structured("Python"))
    assert payload["backend"] == "test"
    assert payload["result_count"] == 1
    assert payload["results"][0]["url"] == "https://docs.python.org"
    assert payload["errors"] == []
