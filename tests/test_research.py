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

    seen = {}

    async def fake_search(**kwargs):
        seen.update(kwargs)
        return [SearchResult("Python", "https://docs.python.org", "Python documentation snippet", "test", 1)], "test", 4

    def fake_enhance(value):
        return f"{value} official", ["python"]

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    monkeypatch.setattr(server, "enhance_query", fake_enhance)
    payload = json.loads(await server.web_search_structured("Python", language="pt-BR", time_range="week"))
    assert payload["backend"] == "test"
    assert payload["result_count"] == 1
    assert payload["results"][0]["url"] == "https://docs.python.org"
    assert payload["errors"] == []
    assert seen["language"] == "pt-BR"
    assert seen["time_range"] == "week"
    assert seen["query"] == "Python official"


@pytest.mark.asyncio
async def test_search_and_read_uses_quality_policy_without_changing_display_query(monkeypatch):
    from searchlight import server

    seen = {}

    async def fake_search(**kwargs):
        seen["search_query"] = kwargs["query"]
        return [SearchResult("Python docs", "https://docs.python.org", "A sufficiently long snippet for testing.", "test", 1)], "test", 4

    async def fake_fetch(*_args, **_kwargs):
        return type("Page", (), {"is_success": True, "status_code": 200, "html": "<html>"})()

    async def fake_extract(*_args, **_kwargs):
        return type("Extracted", (), {"success": True, "text": "Python documentation content", "method": "test", "quality_score": 0.9, "title": "Python docs"})()

    def fake_enhance(query):
        return f"{query} official", ["python"]

    def fake_postprocess(query, results, **kwargs):
        seen["display_query"] = query
        seen["categories"] = kwargs["matched_categories"]
        return results

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    monkeypatch.setattr(server, "fetch_page", fake_fetch)
    monkeypatch.setattr(server, "_extract_content_with_timeout", fake_extract)
    monkeypatch.setattr(server, "enhance_query", fake_enhance)
    monkeypatch.setattr(server, "postprocess", fake_postprocess)

    output = await server.web_search_and_read("python documentation", max_results=1, max_read=1)
    assert '"python documentation"' in output
    assert seen == {
        "search_query": "python documentation official",
        "display_query": "python documentation",
        "categories": ["python"],
    }
