"""Unit tests for search backends."""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from searchlight.search.base import SearchResult
from searchlight.search.duckduckgo import DuckDuckGoBackend
from searchlight.search.brave import BraveBackend
from searchlight.search.searxng import SearXNGBackend
from searchlight.search.byok import GoogleBYOKBackend


class TestSearchResult:
    def test_to_markdown(self):
        r = SearchResult(title="Test", url="https://example.com", snippet="A test", source="test", rank=1)
        md = r.to_markdown()
        assert "**Test**" in md
        assert "https://example.com" in md
        assert "A test" in md


class TestDuckDuckGoBackend:
    def test_name(self):
        assert DuckDuckGoBackend().name == "duckduckgo"

    @pytest.mark.asyncio
    async def test_search_returns_results(self):
        backend = DuckDuckGoBackend()
        mock_results = [
            {"title": "Python Tutorial", "href": "https://docs.python.org", "body": "Learn Python"},
            {"title": "Python Guide", "href": "https://realpython.com", "body": "A comprehensive guide"},
        ]
        with patch.object(backend, "_ddgs") as mock_ddgs:
            mock_ddgs.text.return_value = iter(mock_results)
            # Patch run_in_executor to call the lambda directly
            loop = MagicMock()
            loop.run_in_executor = AsyncMock(side_effect=lambda _, fn: fn())

            with patch("asyncio.get_event_loop", return_value=loop):
                results = await backend.search("Python tutorial", max_results=2)

        assert len(results) == 2
        assert results[0].title == "Python Tutorial"
        assert results[0].source == "duckduckgo"

    @pytest.mark.asyncio
    async def test_search_domain_filter(self):
        backend = DuckDuckGoBackend()
        mock_results = [
            {"title": "Good", "href": "https://docs.python.org/page", "body": "Good result"},
            {"title": "Bad", "href": "https://spam.com/page", "body": "Bad result"},
        ]
        with patch.object(backend, "_ddgs") as mock_ddgs:
            mock_ddgs.text.return_value = iter(mock_results)
            loop = MagicMock()
            loop.run_in_executor = AsyncMock(side_effect=lambda _, fn: fn())
            with patch("asyncio.get_event_loop", return_value=loop):
                results = await backend.search("test", include_domains=["docs.python.org"])

        assert len(results) == 1
        assert results[0].title == "Good"


class TestBraveBackend:
    def test_name(self):
        assert BraveBackend("fake-key").name == "brave"

    @pytest.mark.asyncio
    async def test_search_returns_results(self):
        backend = BraveBackend("fake-key")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "web": {
                "results": [
                    {"title": "Result 1", "url": "https://example.com", "description": "Desc 1"},
                ]
            }
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("searchlight.search.brave.httpx.AsyncClient", return_value=mock_client):
            results = await backend.search("test")

        assert len(results) == 1
        assert results[0].source == "brave"


class TestSearXNGBackend:
    def test_name(self):
        assert SearXNGBackend("https://searx.be").name == "searxng"

    @pytest.mark.asyncio
    async def test_search_returns_results(self):
        backend = SearXNGBackend("https://searx.be")
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "results": [
                {"title": "Test", "url": "https://example.com", "content": "Content"},
            ]
        }

        mock_client = AsyncMock()
        mock_client.get = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch("searchlight.search.searxng.httpx.AsyncClient", return_value=mock_client):
            results = await backend.search("test")

        assert len(results) == 1
        assert results[0].source == "searxng"
