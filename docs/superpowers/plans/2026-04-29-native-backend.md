# Searchlight v3.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace ddgs as primary search backend with a lightweight NativeBackend (direct HTTP + lxml) to achieve <1s search latency while maintaining Bing-quality results.

**Architecture:** Two-tier backend: NativeBackend (primary, httpx+lxml, 0.7s) → DDGSBackend (fallback, ddgs, 0.6-15s). Includes SSL progressive degradation for page reads and smart Chinese/English language routing.

**Tech Stack:** Python 3.14, httpx, lxml, certifi, ddgs (fallback only)

**Dependency graph:** Task 1 → Task 2 → Task 3 → Task 4 (parallel with 5) → Task 5 → Task 6 → Task 7 → Task 8

---

## Task 1: Add certifi dependency to pyproject.toml

**Depends on:** None
**Files:** `pyproject.toml`

- [ ] **Step 1: Add certifi to dependencies**

Find the `dependencies` array in `pyproject.toml` and add `certifi>=2024.0.0`:

```toml
dependencies = [
    "fastmcp>=3.0",
    "httpx>=0.27.0",
    "beautifulsoup4>=4.12",
    "aiosqlite>=0.19",
    "ddgs>=9.0",
    "trafilatura>=1.6",
    "readability-lxml>=0.8",
    "lxml>=4.9",
    "certifi>=2024.0.0",
]
```

- [ ] **Step 2: Reinstall package**

Run: `pip3 install -e .`
Expected: `Successfully installed searchlight-2.0.0` (version bump comes in Task 8)

- [ ] **Step 3: Verify certifi import**

Run: `python3 -c "import certifi; print(certifi.where())"`
Expected: Path to cacert.pem file

- [ ] **Step 4: Commit**

```bash
git add pyproject.toml
git commit -m "chore: add certifi dependency for SSL certificate handling"
```

---

## Task 2: Create NativeBackend — Bing engine

**Depends on:** Task 1
**Files:** Create `src/searchlight/search/native.py`, Modify `tests/test_search.py`

- [ ] **Step 1: Write failing tests for NativeBackend Bing**

Add to `tests/test_search.py` (new class after existing `TestDDGSBackend`):

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_search.py::TestNativeBackend -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'searchlight.search.native'`

- [ ] **Step 3: Create NativeBackend with Bing engine**

Create `src/searchlight/search/native.py`:

```python
"""Lightweight direct HTTP search backend. No browser impersonation."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

import httpx

from searchlight.search.base import SearchBackend, SearchError, SearchResult

logger = logging.getLogger("searchlight.search.native")


class NativeBackend(SearchBackend):
    """Direct HTTP search backend using httpx + lxml.

    Supports 4 modes: auto, bing (international), bing_cn (Chinese), baidu.
    No browser fingerprint impersonation — 19x faster than ddgs for Bing.
    """

    AVAILABLE_BACKENDS = ["auto", "bing", "bing_cn", "baidu"]
    SINGLE_ENGINE_TIMEOUT = 3   # seconds per engine
    TOTAL_TIMEOUT = 10          # seconds total for native attempts

    def __init__(self, preferred_backend: str = "auto"):
        if preferred_backend not in self.AVAILABLE_BACKENDS:
            raise ValueError(f"Unknown backend: {preferred_backend}. Available: {self.AVAILABLE_BACKENDS}")
        self._preferred = preferred_backend
        self._current_backend = preferred_backend
        self._client: httpx.AsyncClient | None = None
        self._baidu_cookies: httpx.Cookies | None = None

    @property
    def name(self) -> str:
        return f"native:{self._current_backend}"

    async def is_available(self) -> bool:
        return True

    async def search(self, query, max_results=10, **kwargs) -> list[SearchResult]:
        """Search with failover across native engines."""
        engines = self._build_failover_chain(query)
        tried: list[str] = []
        start = time.monotonic()

        for engine_name, engine_fn in engines:
            if time.monotonic() - start > self.TOTAL_TIMEOUT:
                break
            self._current_backend = engine_name
            try:
                raw = await asyncio.wait_for(
                    engine_fn(query, max_results),
                    timeout=self.SINGLE_ENGINE_TIMEOUT,
                )
                return self._to_search_results(raw, engine_name)
            except asyncio.TimeoutError:
                tried.append(f"{engine_name} (timeout)")
                logger.warning(f"Native engine {engine_name} timed out")
            except Exception as e:
                tried.append(f"{engine_name} ({type(e).__name__})")
                logger.warning(f"Native engine {engine_name} failed: {e}")

        raise SearchError(
            f"All native engines failed for query: {query[:50]}",
            tried_backends=tried,
        )

    async def health_check(self) -> dict:
        """Lightweight connectivity test via httpx.head."""
        targets = {
            "bing": "https://www.bing.com",
            "baidu": "https://www.baidu.com",
        }
        results = {}
        client = await self._get_client()
        for name, url in targets.items():
            try:
                resp = await client.head(url, follow_redirects=True, timeout=5)
                results[name] = "ok" if resp.status_code < 500 else f"error: HTTP {resp.status_code}"
            except Exception as e:
                results[name] = f"error: {type(e).__name__}"
        return results

    def _build_failover_chain(self, query: str) -> list[tuple[str, callable]]:
        """Build engine priority based on language detection."""
        if self._preferred != "auto":
            engine_map = {
                "bing": ("bing_intl", self._search_bing_intl),
                "bing_cn": ("bing_cn", self._search_bing_cn),
                "baidu": ("baidu", self._search_baidu),
            }
            return [engine_map[self._preferred]]

        lang = self._detect_language(query)
        if lang == "chinese":
            return [
                ("baidu", self._search_baidu),
                ("bing_cn", self._search_bing_cn),
            ]
        else:
            return [
                ("bing_intl", self._search_bing_intl),
                ("baidu", self._search_baidu),
            ]

    def _detect_language(self, query: str) -> str:
        """Detect Chinese characters for routing. Only CJK Unified Ideographs."""
        import unicodedata
        cjk_count = 0
        for c in query:
            try:
                name = unicodedata.name(c, '')
                if name.startswith('CJK UNIFIED'):
                    cjk_count += 1
            except ValueError:
                pass
        ratio = cjk_count / max(len(query), 1)
        return "chinese" if ratio > 0.15 else "english"

    def _to_search_results(self, raw: list[dict], engine: str) -> list[SearchResult]:
        return [
            SearchResult(
                title=r.get("title", ""),
                url=r.get("url", ""),
                snippet=r.get("snippet", ""),
                source=f"native:{engine}",
                rank=i + 1,
                date=r.get("date"),
            )
            for i, r in enumerate(raw)
        ]

    # ─── HTTP Client ──────────────────────────

    async def _get_client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self.SINGLE_ENGINE_TIMEOUT),
                follow_redirects=True,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
                    ),
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                },
            )
        return self._client

    async def close(self):
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ─── Bing Engine ───────────────────────────

    async def _search_bing_intl(self, query, max_results) -> list[dict]:
        return await self._search_bing(query, max_results, ensearch=True)

    async def _search_bing_cn(self, query, max_results) -> list[dict]:
        return await self._search_bing(query, max_results, ensearch=False)

    async def _search_bing(self, query, max_results, ensearch: bool) -> list[dict]:
        client = await self._get_client()
        params = {"q": query, "count": max_results}
        if ensearch:
            params["ensearch"] = "1"
        headers = {"Accept-Language": "en-US,en;q=0.9"} if ensearch else {"Accept-Language": "zh-CN,zh;q=0.9"}
        response = await client.get("https://www.bing.com/search", params=params, headers=headers)
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        return self._parse_bing_html(response.text)

    def _parse_bing_html(self, html: str) -> list[dict]:
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        containers = tree.xpath('//li[contains(@class,"b_algo")]')
        results = []
        for el in containers:
            title_el = el.xpath('.//h2/a')
            if not title_el:
                continue
            snippet_el = el.xpath('.//div[contains(@class,"b_caption")]/p')
            results.append({
                "title": title_el[0].text_content().strip(),
                "url": title_el[0].get("href", ""),
                "snippet": snippet_el[0].text_content().strip() if snippet_el else "",
            })
        return results

    # ─── Baidu Engine (placeholder — implemented in Task 3) ──────

    async def _search_baidu(self, query, max_results) -> list[dict]:
        raise NotImplementedError("Baidu engine — implemented in Task 3")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `python3 -m pytest tests/test_search.py::TestNativeBackend -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add src/searchlight/search/native.py tests/test_search.py
git commit -m "feat: add NativeBackend with Bing engine and unit tests"
```

---

## Task 3: Add Baidu engine to NativeBackend

**Depends on:** Task 2
**Files:** `src/searchlight/search/native.py`, `tests/test_search.py`

- [ ] **Step 1: Write failing tests for Baidu engine**

Add to `tests/test_search.py` inside the existing `TestNativeBackend` class:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_search.py::TestNativeBackend::test_parse_baidu_html -v`
Expected: FAIL — `_parse_baidu_html` not yet implemented

- [ ] **Step 3: Implement Baidu engine**

In `src/searchlight/search/native.py`, replace the `_search_baidu` placeholder with:

```python
    # ─── Baidu Engine ──────────────────────────

    async def _ensure_baidu_session(self):
        """Visit baidu.com to get session cookies."""
        if self._baidu_cookies is not None:
            return
        client = await self._get_client()
        await client.get("https://www.baidu.com/")
        self._baidu_cookies = client.cookies

    async def _search_baidu(self, query, max_results) -> list[dict]:
        """Direct Baidu search with session cookies + ad filtering."""
        await self._ensure_baidu_session()
        client = await self._get_client()
        response = await client.get(
            "https://www.baidu.com/s",
            params={"wd": query, "ie": "utf-8", "rn": max_results},
            headers={"Accept-Language": "zh-CN,zh;q=0.9"},
        )
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        if len(response.text) < 5000:
            self._baidu_cookies = None
            raise Exception(f"Baidu truncated response ({len(response.text)}B)")
        return self._parse_baidu_html(response.text)

    def _parse_baidu_html(self, html: str) -> list[dict]:
        """Parse Baidu SERP HTML with ad filtering."""
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        results = []

        containers = tree.xpath('//div[contains(@class,"c-container")]')
        for el in containers:
            if self._is_baidu_ad(el):
                continue
            title_el = el.xpath('.//h3/a')
            if not title_el:
                continue

            snippet = ""
            for selector in [
                './/div[contains(@class,"c-abstract")]',
                './/span[contains(@class,"content-right")]',
                './/div[contains(@class,"c-span-last")]//span',
            ]:
                snippet_el = el.xpath(selector)
                if snippet_el:
                    snippet = snippet_el[0].text_content().strip()
                    if snippet:
                        break

            results.append({
                "title": title_el[0].text_content().strip(),
                "url": title_el[0].get("href", ""),
                "snippet": snippet,
            })
        return results

    def _is_baidu_ad(self, element) -> bool:
        """4-layer ad detection. Order: attribute → CSS class → redirect domain → text marker."""
        # Layer 1: Attribute markers (most reliable)
        if element.get("cmatchid") or element.get("data-tuiguang"):
            return True

        # Layer 2: CSS class markers
        classes = element.get("class", "")
        if any(cls in classes for cls in ["ec_wise_ad", "ec_youxuan", "ec_bdtb"]):
            return True

        # Layer 3: Redirect domain
        for href in element.xpath('.//a/@href'):
            if "simba.taobao.com" in href or "pos.baidu.com" in href:
                return True

        # Layer 4: Text marker (direct child text only — avoids false positives on organic snippets)
        for child in element:
            child_text = child.text or ""
            if "广告" in child_text or "商业推广" in child_text:
                return True

        return False
```

- [ ] **Step 4: Run all NativeBackend tests**

Run: `python3 -m pytest tests/test_search.py::TestNativeBackend -v`
Expected: ALL PASS (20 tests)

- [ ] **Step 5: Commit**

```bash
git add src/searchlight/search/native.py tests/test_search.py
git commit -m "feat: add Baidu engine with ad filtering to NativeBackend"
```

---

## Task 4: Fix SSL progressive degradation in fetcher

**Depends on:** Task 1 (certifi must be installed)
**Files:** `src/searchlight/reader/fetcher.py`, `tests/test_reader.py`

- [ ] **Step 1: Write failing tests for SSL retry**

Add to `tests/test_reader.py` (new class at end of file):

```python
class TestSSLRetry:
    @pytest.mark.asyncio
    async def test_fetch_ssl_fallback_on_verification_error(self):
        """Should retry with verify=False on SSLCertVerificationError."""
        from unittest.mock import patch, AsyncMock
        import ssl

        call_count = 0

        async def mock_do_fetch(url, timeout, verify):
            nonlocal call_count
            call_count += 1
            if call_count == 1 and verify is not False:
                raise ssl.SSLCertVerificationError(0, "certificate verify failed")
            from searchlight.reader.fetcher import FetchedPage
            return FetchedPage(
                url=url, status_code=200, content_type="text/html",
                html="<html>ok</html>", elapsed_ms=100
            )

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page
            result = await fetch_page("https://example.com")
            assert result.status_code == 200
            assert call_count == 2

    @pytest.mark.asyncio
    async def test_fetch_no_retry_on_non_ssl_error(self):
        """Should NOT retry on non-SSL connection errors."""
        from unittest.mock import patch
        import httpx

        async def mock_do_fetch(url, timeout, verify):
            raise httpx.ConnectError("DNS resolution failed")

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page
            import pytest
            with pytest.raises(httpx.ConnectError):
                await fetch_page("https://nonexistent.example.com")
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `python3 -m pytest tests/test_reader.py::TestSSLRetry -v`
Expected: FAIL — `_do_fetch` function doesn't exist yet

- [ ] **Step 3: Implement SSL progressive degradation**

Replace the entire content of `src/searchlight/reader/fetcher.py` with:

```python
"""HTTP fetcher — lightweight web page fetching with SSL progressive degradation."""

from __future__ import annotations

import logging
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import certifi
import httpx

logger = logging.getLogger("searchlight.reader.fetcher")

DEFAULT_TIMEOUT = 15.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

FETCH_HEADERS = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


@dataclass
class FetchedPage:
    url: str
    status_code: int
    content_type: str
    html: str
    encoding: str = "utf-8"
    elapsed_ms: int = 0

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


async def fetch_page(url: str, timeout: float = DEFAULT_TIMEOUT) -> FetchedPage:
    """Fetch a web page with SSL progressive degradation.

    Primary: certifi CA bundle (comprehensive intermediate certs).
    Fallback: verify=False only on ssl.SSLCertVerificationError.
    """
    try:
        return await _do_fetch(url, timeout, verify=certifi.where())
    except ssl.SSLCertVerificationError:
        logger.warning(f"SSL verification failed for {url}, retrying without verification")
        return await _do_fetch(url, timeout, verify=False)


async def _do_fetch(url: str, timeout: float, verify) -> FetchedPage:
    """Internal fetch with configurable SSL verification."""
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        verify=verify,
        headers=FETCH_HEADERS,
    ) as client:
        response = await client.get(url)
    elapsed = int((time.monotonic() - start) * 1000)

    content_type = response.headers.get("content-type", "text/html")
    encoding = response.encoding or "utf-8"

    return FetchedPage(
        url=str(response.url),
        status_code=response.status_code,
        content_type=content_type,
        html=response.text,
        encoding=encoding,
        elapsed_ms=elapsed,
    )


def is_valid_url(url: str) -> bool:
    """Check if a URL is valid HTTP/HTTPS."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False
```

- [ ] **Step 4: Run all reader tests**

Run: `python3 -m pytest tests/test_reader.py -v`
Expected: ALL PASS (existing + 2 new tests)

- [ ] **Step 5: Commit**

```bash
git add src/searchlight/reader/fetcher.py tests/test_reader.py
git commit -m "fix: SSL progressive degradation with certifi CA bundle"
```

---

## Task 5: Update DDGSBackend timeouts

**Depends on:** Task 2 (NativeBackend must exist as alternative)
**Files:** `src/searchlight/search/ddgs_backend.py`, `tests/test_search.py`

- [ ] **Step 1: Update timeout constants and failover chain**

In `src/searchlight/search/ddgs_backend.py`, update lines 23-26:

```python
    FAILOVER_CHAIN = ["yandex", "bing", "duckduckgo", "auto"]
    SINGLE_BACKEND_TIMEOUT = 10  # seconds per backend (reduced from 15, ddgs is now fallback)
    MAX_FAILOVER_ATTEMPTS = 2    # max backends to try (reduced from 3)
    TOTAL_TIMEOUT = 15           # overall timeout (reduced from 30)
```

- [ ] **Step 2: Update test assertions**

In `tests/test_search.py`, update `test_timeout_constants` in `TestDDGSBackend`:

```python
    def test_timeout_constants(self):
        assert DDGSBackend.SINGLE_BACKEND_TIMEOUT == 10
        assert DDGSBackend.MAX_FAILOVER_ATTEMPTS == 2
        assert DDGSBackend.TOTAL_TIMEOUT == 15
```

- [ ] **Step 3: Run tests**

Run: `python3 -m pytest tests/test_search.py -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add src/searchlight/search/ddgs_backend.py tests/test_search.py
git commit -m "perf: reduce DDGSBackend timeouts for fallback role"
```

---

## Task 6: Update SearchStats with ssl_fallbacks and get_fastest_backend

**Depends on:** Task 2
**Files:** `src/searchlight/server.py`

- [ ] **Step 1: Update SearchStats dataclass**

Find the `SearchStats` dataclass in `server.py` and update it:

```python
@dataclass
class SearchStats:
    total_searches: int = 0
    cache_hits: int = 0
    errors: int = 0
    ssl_fallbacks: int = 0
    backend_usage: dict[str, int] = field(default_factory=dict)
    total_latency_ms: int = 0

    def record(self, backend: str, latency_ms: int, cache_hit: bool = False, error: bool = False):
        self.total_searches += 1
        if cache_hit:
            self.cache_hits += 1
        if error:
            self.errors += 1
        self.backend_usage[backend] = self.backend_usage.get(backend, 0) + 1
        self.total_latency_ms += latency_ms

    @property
    def avg_latency_ms(self) -> float:
        return self.total_latency_ms / max(self.total_searches, 1)

    @property
    def cache_hit_rate(self) -> str:
        return f"{self.cache_hits / max(self.total_searches, 1):.0%}"

    def get_fastest_backend(self) -> str:
        """Return the most-used backend name (proxy for most successful/fastest)."""
        if not self.backend_usage:
            return "auto"
        return max(self.backend_usage, key=self.backend_usage.get)
```

- [ ] **Step 2: Update _error_markdown to use get_fastest_backend**

Find `_error_markdown` in `server.py` and update the suggestions to use dynamic backend:

```python
    fastest = _stats.get_fastest_backend()
    if isinstance(error, SearchError):
        suggestions = [
            f"**Tried**: {', '.join(error.tried_backends)}",
            f"- Try: `web_search(query='simpler query')` with a shorter query",
            f"- Try: `search_config(action='set_backend', backend='{fastest}')` to use fastest backend",
            f"- Try: `search_config(action='health_check')` to diagnose connectivity",
            "- Wait a moment and retry — rate limiting may be temporary",
        ]
```

- [ ] **Step 3: Run all tests**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 4: Commit**

```bash
git add src/searchlight/server.py
git commit -m "feat: add ssl_fallbacks counter and get_fastest_backend to SearchStats"
```

---

## Task 7: Update server.py routing — NativeBackend primary

**Depends on:** Tasks 2, 3, 5, 6
**Files:** `src/searchlight/server.py`

- [ ] **Step 1: Add NativeBackend import and singletons**

At the top of `server.py`, add import alongside existing DDGSBackend import:

```python
from searchlight.search.native import NativeBackend
```

Replace the existing `_backend` singleton block with:

```python
_native: Optional[NativeBackend] = None
_ddgs: Optional[DDGSBackend] = None


def _get_native_backend() -> NativeBackend:
    global _native
    if _native is None:
        _native = NativeBackend(preferred_backend=_get_config().backend)
    return _native


def _get_ddgs_backend() -> DDGSBackend:
    global _ddgs
    if _ddgs is None:
        _ddgs = DDGSBackend(preferred_backend="yandex")
    return _ddgs
```

- [ ] **Step 2: Replace `_search_with_fallback` function**

Replace the existing `_search_with_fallback` function body with:

```python
async def _search_with_fallback(
    query: str,
    max_results: int = 10,
    time_range: Optional[str] = None,
    backend_override: Optional[str] = None,
) -> tuple[list[SearchResult], str, int]:
    """Search with NativeBackend primary, DDGSBackend fallback."""
    start = time.monotonic()

    # Determine if override forces ddgs-only (backends NativeBackend doesn't support)
    ddgs_only = backend_override not in NativeBackend.AVAILABLE_BACKENDS if backend_override else False

    if not ddgs_only:
        try:
            native = _get_native_backend()
            if backend_override and backend_override in NativeBackend.AVAILABLE_BACKENDS:
                native = NativeBackend(preferred_backend=backend_override)
            results = await native.search(query=query, max_results=max_results)
            elapsed = int((time.monotonic() - start) * 1000)
            return results, native.name, elapsed
        except (SearchError, asyncio.TimeoutError):
            pass  # fall through to ddgs

    # Fallback to DDGS
    ddgs = _get_ddgs_backend()
    results = await ddgs.search(query=query, max_results=max_results)
    elapsed = int((time.monotonic() - start) * 1000)
    return results, ddgs.name, elapsed
```

- [ ] **Step 3: Update `search_config` tool — set_backend action**

Find the `set_backend` action in the `search_config` function and replace with:

```python
        if action == "set_backend":
            if not backend:
                return "## Error\n\nBackend name required."
            global _native, _ddgs
            if backend in NativeBackend.AVAILABLE_BACKENDS:
                _native = NativeBackend(preferred_backend=backend)
            elif backend in DDGSBackend.AVAILABLE_BACKENDS:
                _ddgs = DDGSBackend(preferred_backend=backend)
            else:
                return f"## Error\n\nUnknown backend: {backend}"
            cfg.backend = backend
            return f"## Backend Changed\n\nDefault backend set to **{cfg.backend}**."
```

- [ ] **Step 4: Update `search_config` tool — status action**

Find the `status` action and replace with:

```python
        if action == "status":
            native = _get_native_backend()
            ddgs = _get_ddgs_backend()
            cache = _get_cache()
            cache_stats = await cache.stats()
            backend_usage = ", ".join(f"{k}({v})" for k, v in sorted(_stats.backend_usage.items()))
            return (
                f"## Searchlight v3.0\n\n"
                f"- **Native Backend**: {native._preferred} (primary)\n"
                f"- **DDGS Backend**: {ddgs._preferred} (fallback)\n"
                f"- **Max content**: {cfg.max_content_length:,} chars\n\n"
                f"### Cache\n"
                f"- Entries: {cache_stats['entries']}\n"
                f"- Size: {cache_stats['size_mb']} MB\n"
                f"- TTL: {cfg.cache_ttl_hours}h\n\n"
                f"### Statistics\n"
                f"- Searches: {_stats.total_searches} | Cache hits: {_stats.cache_hits} ({_stats.cache_hit_rate}) | Errors: {_stats.errors}\n"
                f"- Avg latency: {_stats.avg_latency_ms:.0f}ms\n"
                f"- Backend usage: {backend_usage}\n"
                f"- SSL fallbacks: {_stats.ssl_fallbacks}"
            )
```

- [ ] **Step 5: Update `search_config` tool — health_check action**

Find the `health_check` action and replace with:

```python
        if action == "health_check":
            native = _get_native_backend()
            native_health = await native.health_check()
            ddgs = _get_ddgs_backend()
            ddgs_health = await ddgs.health_check()
            all_health = {**native_health, **{f"ddgs:{k}": v for k, v in ddgs_health.items()}}
            rows = "\n".join(f"| {k} | {v} |" for k, v in all_health.items())
            return f"## Backend Health Check\n\n| Engine | Status |\n|--------|--------|\n{rows}"
```

- [ ] **Step 6: Run all tests**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add src/searchlight/server.py
git commit -m "feat: route searches through NativeBackend with DDGS fallback"
```

---

## Task 8: Update config validation

**Depends on:** Task 2
**Files:** `src/searchlight/config.py`

- [ ] **Step 1: Add ALL_BACKENDS and update validation**

In `config.py`, add backend constants and update the config loading:

```python
from searchlight.search.native import NativeBackend
from searchlight.search.ddgs_backend import DDGSBackend

ALL_BACKENDS = set(NativeBackend.AVAILABLE_BACKENDS) | set(DDGSBackend.AVAILABLE_BACKENDS)
```

In the config loading function (e.g., `from_env()` or `load_config()`), add validation:

```python
    backend = _env("BACKEND", "auto")
    if backend not in ALL_BACKENDS:
        raise ValueError(f"Unknown backend: {backend}. Available: {sorted(ALL_BACKENDS)}")
```

Note: Use the existing `_env()` helper function pattern — do NOT replace with `os.getenv()` directly.

- [ ] **Step 2: Run all tests**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS

- [ ] **Step 3: Commit**

```bash
git add src/searchlight/config.py
git commit -m "feat: validate backend names for native + ddgs engines"
```

---

## Task 9: Bump version and run full verification

**Depends on:** Tasks 1-8
**Files:** `pyproject.toml`

- [ ] **Step 1: Bump version to 3.0.0**

In `pyproject.toml`, change version to:

```toml
version = "3.0.0"
```

- [ ] **Step 2: Reinstall**

Run: `pip3 install -e .`
Expected: `Successfully installed searchlight-3.0.0`

- [ ] **Step 3: Run full test suite**

Run: `python3 -m pytest tests/ -v`
Expected: ALL PASS (~37 tests)

- [ ] **Step 4: Verify import chain**

Run: `python3 -c "from searchlight.search.native import NativeBackend; print(NativeBackend.AVAILABLE_BACKENDS)"`
Expected: `['auto', 'bing', 'bing_cn', 'baidu']`

Run: `python3 -c "from searchlight.server import mcp; print('OK')"`
Expected: `OK`

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml
git commit -m "chore: bump version to 3.0.0"
```

---

## Verification Checklist

After all tasks are complete:

- [ ] `python3 -m pytest tests/ -v` — All ~37 tests pass
- [ ] `python3 -c "from searchlight.search.native import NativeBackend"` — Import succeeds
- [ ] `python3 -c "from searchlight.server import mcp"` — Server imports succeed
- [ ] Restart Claude Code session to reload MCP server
- [ ] **MCP Round 1**: `search_config(action="clear_cache")` then `web_search("Python asyncio tutorial")` — Response header shows "native:bing", latency <2s
- [ ] **MCP Round 2**: Repeat same search — Shows `cache:HIT`
- [ ] **MCP Round 3**: `search_config(action="health_check")` — Shows bing + baidu + ddgs engines
- [ ] **MCP Round 4**: `search_config(action="status")` — Shows "Searchlight v3.0", Native Backend line, backend usage
- [ ] **MCP Round 5**: `web_search_and_read("Python asyncio tutorial", max_read=2)` — Total <5s
- [ ] **MCP Round 6**: `web_search("Python asyncio 教程")` — Shows "native:baidu", Chinese results
