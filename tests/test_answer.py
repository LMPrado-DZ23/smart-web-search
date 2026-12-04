"""Tests for the extractive web_answer tool (F3)."""

import pytest

from searchlight import server
from searchlight.search.base import SearchResult


def _result(url: str = "https://docs.example/a") -> SearchResult:
    return SearchResult(
        title="Asyncio docs",
        url=url,
        snippet="Official asyncio documentation with a long enough snippet.",
        source="test",
        rank=1,
    )


@pytest.mark.asyncio
async def test_answer_cites_the_source_sentence(monkeypatch):
    seen = {}

    async def fake_search(**kwargs):
        seen.update(kwargs)
        return [_result()], "fake", 1

    async def fake_read(_url, max_length=10000, mode="full"):
        return (
            "Intro paragraph.\n\n"
            "Asyncio uses an event loop to schedule coroutines in Python.\n\n"
            "Closing notes."
        )

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    monkeypatch.setattr(server, "web_read", fake_read)

    output = await server.web_answer(
        "how does the asyncio event loop work",
        language="en",
        time_range="week",
    )

    assert "event loop" in output
    assert "https://docs.example/a" in output
    assert "### Evidence" in output
    assert seen["language"] == "en"
    assert seen["time_range"] == "week"


@pytest.mark.asyncio
async def test_no_match_says_so_instead_of_guessing(monkeypatch):
    async def fake_search(**_kwargs):
        return [_result()], "fake", 1

    async def fake_read(_url, max_length=10000, mode="full"):
        return "Sourdough bread needs time and warmth."

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    monkeypatch.setattr(server, "web_read", fake_read)

    output = await server.web_answer("quantum chromodynamics lattice")

    assert "No supporting passage" in output
    # No unsupported source text is echoed back as if it answered the question.
    assert "sourdough" not in output.lower()


@pytest.mark.asyncio
async def test_failed_reads_are_skipped(monkeypatch):
    async def fake_search(**_kwargs):
        return [_result("https://docs.example/a"), _result("https://docs.example/b")], "fake", 1

    async def fake_read(url, max_length=10000, mode="full"):
        if url.endswith("/b"):
            return "## Error\n\nContent extraction timed out"
        return "Asyncio uses an event loop to schedule coroutines."

    monkeypatch.setattr(server, "_search_with_fallback", fake_search)
    monkeypatch.setattr(server, "web_read", fake_read)

    output = await server.web_answer("asyncio event loop")
    assert "https://docs.example/a" in output
    assert "https://docs.example/b" not in output


@pytest.mark.asyncio
async def test_source_limit_is_validated():
    assert "between 1 and 5" in await server.web_answer("anything", max_sources=0)
    assert "between 1 and 5" in await server.web_answer("anything", max_sources=6)
