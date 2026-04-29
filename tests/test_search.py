"""Unit tests for ddgs backend."""

import pytest
from unittest.mock import patch, MagicMock, AsyncMock

from searchlight.search.base import SearchResult, SearchError
from searchlight.search.ddgs_backend import DDGSBackend


class TestSearchResult:
    def test_to_markdown(self):
        r = SearchResult(title="Test", url="https://example.com", snippet="A test", source="test", rank=1)
        md = r.to_markdown()
        assert "**Test**" in md
        assert "https://example.com" in md

    def test_default_fields(self):
        r = SearchResult(title="T", url="u", snippet="s", source="src", rank=1)
        assert r.date is None
        assert r.cached is False
        assert r.source_type == ""


class TestDDGSBackend:
    def test_default_backend(self):
        be = DDGSBackend()
        assert be.preferred_backend == "auto"
        assert be.name == "ddgs:auto"

    def test_custom_backend(self):
        be = DDGSBackend(preferred_backend="google")
        assert be.preferred_backend == "google"

    def test_invalid_backend(self):
        with pytest.raises(ValueError, match="Unknown backend"):
            DDGSBackend(preferred_backend="nonexistent")

    def test_failover_chain_limited(self):
        be = DDGSBackend(preferred_backend="google")
        chain = be._build_failover_chain()
        assert chain[0] == "google"
        assert len(chain[: be.MAX_FAILOVER_ATTEMPTS]) == be.MAX_FAILOVER_ATTEMPTS

    def test_timeout_constants(self):
        assert DDGSBackend.SINGLE_BACKEND_TIMEOUT == 10
        assert DDGSBackend.MAX_FAILOVER_ATTEMPTS == 2
        assert DDGSBackend.TOTAL_TIMEOUT == 15

    @pytest.mark.asyncio
    async def test_search_returns_results(self):
        mock_results = [
            {"title": "Python Tutorial", "href": "https://docs.python.org", "body": "Learn Python"},
            {"title": "Python Guide", "href": "https://realpython.com", "body": "A comprehensive guide"},
        ]
        with patch("searchlight.search.ddgs_backend.asyncio.to_thread") as mock_thread:
            mock_thread.return_value = mock_results
            be = DDGSBackend()
            results = await be.search("Python tutorial", max_results=2)

        assert len(results) == 2
        assert results[0].title == "Python Tutorial"
        assert results[0].source == "ddgs:auto"

    @pytest.mark.asyncio
    async def test_search_failover(self):
        call_count = 0

        def mock_to_thread(fn, *args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise ConnectionError("Network error")
            return [{"title": "Result", "href": "https://example.com", "body": "OK"}]

        with patch("searchlight.search.ddgs_backend.asyncio.to_thread", side_effect=mock_to_thread):
            be = DDGSBackend(preferred_backend="auto")
            results = await be.search("test query")

        assert len(results) == 1
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_search_all_fail(self):
        with patch("searchlight.search.ddgs_backend.asyncio.to_thread", side_effect=ConnectionError("fail")):
            be = DDGSBackend()
            with pytest.raises(SearchError, match="All"):
                await be.search("test query")

    @pytest.mark.asyncio
    async def test_is_available(self):
        be = DDGSBackend()
        assert await be.is_available() is True

    @pytest.mark.asyncio
    async def test_health_check_uses_httpx(self):
        """Health check should use httpx.head, not ddgs search."""
        import httpx as real_httpx

        mock_response = MagicMock()
        mock_response.status_code = 200

        mock_client = AsyncMock()
        mock_client.head = AsyncMock(return_value=mock_response)
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=None)

        with patch.object(real_httpx, "AsyncClient", return_value=mock_client):
            be = DDGSBackend()
            results = await be.health_check()

        assert "duckduckgo" in results
        assert "bing" in results
        assert "google" in results
        assert results["duckduckgo"] == "ok"

    @pytest.mark.asyncio
    async def test_search_empty_results(self):
        with patch("searchlight.search.ddgs_backend.asyncio.to_thread", return_value=[]):
            be = DDGSBackend()
            results = await be.search("obscure query")
        assert results == []


# ─── NativeBackend Tests ────────────────────────────────────────────

class TestNativeBackend:
    def test_default_backend(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert be._preferred == "auto"

    def test_custom_backend(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="bing")
        assert be._preferred == "bing"

    def test_invalid_backend(self):
        from searchlight.search.native import NativeBackend
        import pytest
        with pytest.raises(ValueError, match="Unknown backend"):
            NativeBackend(preferred_backend="invalid")

    def test_available_backends(self):
        from searchlight.search.native import NativeBackend
        assert "auto" in NativeBackend.AVAILABLE_BACKENDS
        assert "bing" in NativeBackend.AVAILABLE_BACKENDS
        assert "bing_cn" in NativeBackend.AVAILABLE_BACKENDS
        assert "baidu" in NativeBackend.AVAILABLE_BACKENDS

    def test_name_property(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="bing")
        be._current_backend = "bing_intl"
        assert be.name == "native:bing_intl"

    @pytest.mark.asyncio
    async def test_is_available(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert await be.is_available() is True

    def test_parse_bing_html(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body><ol id="b_results">
            <li class="b_algo">
                <h2><a href="https://example.com/python">Python Asyncio Tutorial</a></h2>
                <div class="b_caption"><p>Learn asyncio in Python step by step</p></div>
            </li>
            <li class="b_algo">
                <h2><a href="https://example.com/realpython">Real Python Async</a></h2>
                <div class="b_caption"><p>Complete guide to async programming</p></div>
            </li>
        </ol></body></html>'''
        results = be._parse_bing_html(html)
        assert len(results) == 2
        assert results[0]["title"] == "Python Asyncio Tutorial"
        assert results[0]["url"] == "https://example.com/python"
        assert results[0]["snippet"] == "Learn asyncio in Python step by step"
        assert results[1]["title"] == "Real Python Async"

    def test_parse_bing_html_empty(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        results = be._parse_bing_html("<html><body></body></html>")
        assert results == []

    def test_parse_bing_html_no_snippet(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body><ol id="b_results">
            <li class="b_algo">
                <h2><a href="https://example.com">Title Only</a></h2>
            </li>
        </ol></body></html>'''
        results = be._parse_bing_html(html)
        assert len(results) == 1
        assert results[0]["snippet"] == ""

    # ─── Baidu Engine Tests ────────────────────────────────────────────

    def test_parse_baidu_html(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body>
            <div class="c-container" id="1">
                <h3 class="t"><a href="http://www.baidu.com/link?url=abc">Python asyncio 教程</a></h3>
                <div class="c-abstract">学习 Python asyncio 的完整指南</div>
            </div>
            <div class="c-container" id="2">
                <h3 class="t"><a href="http://www.baidu.com/link?url=def">异步编程入门</a></h3>
                <div class="c-abstract">Python 异步编程从零开始</div>
            </div>
        </body></html>'''
        results = be._parse_baidu_html(html)
        assert len(results) == 2
        assert results[0]["title"] == "Python asyncio 教程"
        assert "baidu.com/link" in results[0]["url"]
        assert results[0]["snippet"] == "学习 Python asyncio 的完整指南"

    def test_parse_baidu_html_ads_filtered(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body>
            <div class="c-container" id="1">
                <h3 class="t"><a href="http://www.baidu.com/link?url=abc">Organic Result</a></h3>
                <div class="c-abstract">Good content</div>
            </div>
            <div class="ec_wise_ad" data-tuiguang="1">
                <h3><a href="http://ad.com">Ad Title</a></h3>
                <span>广告</span>
            </div>
            <div class="c-container" id="3" cmatchid="12345">
                <h3><a href="http://www.baidu.com/link?url=ad2">Sponsored</a></h3>
            </div>
        </body></html>'''
        results = be._parse_baidu_html(html)
        assert len(results) == 1
        assert results[0]["title"] == "Organic Result"

    def test_parse_baidu_html_empty(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        results = be._parse_baidu_html("<html><body></body></html>")
        assert results == []

    def test_detect_language_english(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert be._detect_language("Python asyncio tutorial") == "english"

    def test_detect_language_chinese(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert be._detect_language("Python asyncio 教程") == "chinese"

    def test_detect_language_mixed_short(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert be._detect_language("Python 教程") == "chinese"  # 2/9 = 0.22 > 0.15

    def test_detect_language_japanese_excluded(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        assert be._detect_language("Python チュートリアル") == "english"

    def test_build_failover_chain_auto_english(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("Python asyncio")
        assert chain[0][0] == "bing_intl"
        assert chain[1][0] == "baidu"

    def test_build_failover_chain_auto_chinese(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("Python 教程")
        assert chain[0][0] == "baidu"
        assert chain[1][0] == "bing_cn"

    def test_build_failover_chain_specific_bing(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="bing")
        chain = be._build_failover_chain("anything")
        assert len(chain) == 1
        assert chain[0][0] == "bing_intl"
