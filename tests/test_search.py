"""Unit tests for search backends."""

import pytest

from searchlight.search.base import SearchResult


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
        with pytest.raises(ValueError, match="Unknown backend"):
            NativeBackend(preferred_backend="invalid")

    def test_available_backends(self):
        from searchlight.search.native import NativeBackend
        assert "auto" in NativeBackend.AVAILABLE_BACKENDS
        assert "bing" in NativeBackend.AVAILABLE_BACKENDS
        assert "bing_cn" in NativeBackend.AVAILABLE_BACKENDS
        assert "baidu" in NativeBackend.AVAILABLE_BACKENDS
        assert "searxng" in NativeBackend.AVAILABLE_BACKENDS

    def test_searxng_is_optional_and_validates_endpoint(self, monkeypatch):
        from searchlight.search.native import NativeBackend
        monkeypatch.delenv("SEARXNG_URL", raising=False)
        backend = NativeBackend()
        assert "searxng" not in [name for name, _ in backend._build_failover_chain("public docs")]
        monkeypatch.setenv("SEARXNG_URL", "http://localhost:8080")
        assert "searxng" in [name for name, _ in backend._build_failover_chain("public docs")]
        monkeypatch.setenv("SEARXNG_URL", "https://user:pass@example.com")
        with pytest.raises(ValueError, match="credentials"):
            backend._build_failover_chain("public docs")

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

    def test_normalize_language_rejects_header_injection(self):
        from searchlight.search.native import _normalize_language, _normalize_time_range

        assert _normalize_language("pt-BR") == "pt-br"
        assert _normalize_language("pt\r\nX-Injected: yes") is None
        assert _normalize_time_range("WEEK") == "week"
        assert _normalize_time_range("last-hour") is None

    @pytest.mark.asyncio
    async def test_language_context_is_scoped_to_engine_task(self):
        from searchlight.search.native import NativeBackend

        backend = NativeBackend()
        observed = []

        async def engine(_query, _max_results):
            observed.append(backend._language_headers()["Accept-Language"])
            return []

        await backend._invoke_engine(engine, "consulta", 3, "pt-br")
        assert observed == ["pt-br,en-US;q=0.7"]
        assert backend._language_headers()["Accept-Language"] == "en-US,en;q=0.9"

    @pytest.mark.asyncio
    async def test_time_range_context_is_scoped_to_engine_task(self):
        from searchlight.search.native import NativeBackend

        backend = NativeBackend()
        observed = []

        async def engine(_query, _max_results):
            observed.append(backend._time_range_value())
            return []

        await backend._invoke_engine(engine, "consulta", 3, "pt-br", "week")
        assert observed == ["week"]
        assert backend._time_range_value() is None

    def test_build_failover_chain_auto_english(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("Python asyncio")
        assert chain[0][0] == "brave"
        assert chain[1][0] == "duckduckgo"
        assert chain[2][0] == "bing_intl"
        assert chain[3][0] == "yandex"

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

    # ─── Yandex Engine Tests ──────────────────────────────────────────

    def test_parse_yandex_html(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body><ul class="serp-list">
            <li class="serp-item">
                <h3><a href="https://example.com/python">Python Asyncio Tutorial</a></h3>
                <div class="text">Learn asyncio in Python step by step</div>
            </li>
            <li class="serp-item">
                <h3><a href="https://example.com/realpython">Real Python Async</a></h3>
                <div class="text">Complete guide to async programming</div>
            </li>
        </ul></body></html>'''
        results = be._parse_yandex_html(html)
        assert len(results) == 2
        assert results[0]["title"] == "Python Asyncio Tutorial"
        assert results[0]["url"] == "https://example.com/python"
        assert results[0]["snippet"] == "Learn asyncio in Python step by step"

    def test_parse_yandex_html_empty(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        results = be._parse_yandex_html("<html><body></body></html>")
        assert results == []

    def test_build_failover_chain_specific_yandex(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="yandex")
        chain = be._build_failover_chain("anything")
        assert len(chain) == 1
        assert chain[0][0] == "yandex"

    def test_available_backends_includes_yandex(self):
        from searchlight.search.native import NativeBackend
        assert "yandex" in NativeBackend.AVAILABLE_BACKENDS

    # ─── Brave Engine Tests ───────────────────────────────────────────

    def test_parse_brave_html(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body>
            <div data-type="web">
                <a href="https://example.com/python"><div class="title">Python Asyncio Tutorial</div></a>
                <div class="snippet"><div class="content">Learn asyncio in Python step by step</div></div>
            </div>
            <div data-type="web">
                <a href="https://example.com/realpython"><div class="title">Real Python Async</div></a>
                <div class="snippet"><div class="content">Complete guide to async programming</div></div>
            </div>
        </body></html>'''
        results = be._parse_brave_html(html)
        assert len(results) == 2
        assert results[0]["title"] == "Python Asyncio Tutorial"
        assert results[0]["url"] == "https://example.com/python"
        assert results[0]["snippet"] == "Learn asyncio in Python step by step"

    def test_parse_brave_html_empty(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        results = be._parse_brave_html("<html><body></body></html>")
        assert results == []

    def test_build_failover_chain_specific_brave(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="brave")
        chain = be._build_failover_chain("anything")
        assert len(chain) == 1
        assert chain[0][0] == "brave"

    def test_build_failover_chain_auto_english_includes_brave(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("Python asyncio")
        engine_names = [c[0] for c in chain]
        assert "brave" in engine_names

    def test_explicit_chinese_language_overrides_query_detection(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("API documentation", language="zh-CN")
        assert [name for name, _ in chain] == ["baidu", "bing_cn"]

    def test_explicit_non_chinese_language_keeps_global_chain(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("中文查询", language="en-US")
        names = [name for name, _ in chain]
        assert names[0] == "google_cse" or names[0] == "brave"
        assert "bing_cn" not in names

    def test_available_backends_includes_brave(self):
        from searchlight.search.native import NativeBackend
        assert "brave" in NativeBackend.AVAILABLE_BACKENDS

    # ─── DuckDuckGo Engine Tests ────────────────────────────────────────

    def test_parse_duckduckgo_html(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body>
            <div class="body">
                <a class="result__a" href="https://example.com/python">Python Asyncio Tutorial</a>
                <a class="result__snippet">Learn asyncio in Python step by step</a>
            </div>
            <div class="body">
                <a class="result__a" href="https://example.com/realpython">Real Python Async</a>
                <a class="result__snippet">Complete guide to async programming</a>
            </div>
        </body></html>'''
        results = be._parse_duckduckgo_html(html)
        assert len(results) == 2
        assert results[0]["title"] == "Python Asyncio Tutorial"
        assert results[0]["url"] == "https://example.com/python"
        assert results[0]["snippet"] == "Learn asyncio in Python step by step"

    def test_parse_duckduckgo_html_filters_internal_urls(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        html = '''<html><body>
            <div class="body">
                <a class="result__a" href="https://duckduckgo.com/y.js?ad=1">Ad Result</a>
            </div>
            <div class="body">
                <a class="result__a" href="https://example.com/real">Good Result</a>
                <a class="result__snippet">Good content</a>
            </div>
        </body></html>'''
        results = be._parse_duckduckgo_html(html)
        assert len(results) == 1
        assert results[0]["title"] == "Good Result"

    def test_parse_duckduckgo_html_empty(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend()
        results = be._parse_duckduckgo_html("<html><body></body></html>")
        assert results == []

    def test_build_failover_chain_specific_duckduckgo(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="duckduckgo")
        chain = be._build_failover_chain("anything")
        assert len(chain) == 1
        assert chain[0][0] == "duckduckgo"

    def test_build_failover_chain_auto_english_includes_duckduckgo(self):
        from searchlight.search.native import NativeBackend
        be = NativeBackend(preferred_backend="auto")
        chain = be._build_failover_chain("Python asyncio")
        engine_names = [c[0] for c in chain]
        assert "duckduckgo" in engine_names

    def test_available_backends_includes_duckduckgo(self):
        from searchlight.search.native import NativeBackend
        assert "duckduckgo" in NativeBackend.AVAILABLE_BACKENDS
