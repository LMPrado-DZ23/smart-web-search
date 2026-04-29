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

    def _build_failover_chain(self, query: str = "") -> list[tuple[str, callable]]:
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
        return "chinese" if ratio > 0.10 else "english"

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

    def _resolve_bing_url(self, url: str) -> str:
        """Extract actual URL from Bing redirect URL (bing.com/ck/a?...&u=base64)."""
        if "bing.com/ck/" not in url:
            return url
        import base64
        import re
        match = re.search(r'[&?]u=([a-z]\d)([a-zA-Z0-9+/=_-]+)', url)
        if match:
            try:
                actual = base64.b64decode(match.group(2) + '==').decode('utf-8')
                if actual.startswith('http'):
                    return actual
            except Exception:
                pass
        return url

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
                "url": self._resolve_bing_url(title_el[0].get("href", "")),
                "snippet": snippet_el[0].text_content().strip() if snippet_el else "",
            })
        return results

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

            # URL: prefer mu attribute (real URL) over href (redirect)
            url = el.get("mu", "") or title_el[0].get("href", "")
            if url.startswith("http://nourl."):
                url = title_el[0].get("href", "")

            snippet = ""
            for selector in [
                './/div[contains(@class,"cos-row")]',       # Modern Baidu (2025+)
                './/div[contains(@class,"content-gap")]',   # Alternative modern
                './/div[contains(@class,"c-abstract")]',    # Legacy Baidu
                './/span[contains(@class,"content-right")]',
            ]:
                snippet_el = el.xpath(selector)
                if snippet_el:
                    snippet = snippet_el[0].text_content().strip()
                    if snippet:
                        break

            results.append({
                "title": title_el[0].text_content().strip(),
                "url": url,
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
