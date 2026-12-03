"""Lightweight direct HTTP search backend. No browser impersonation."""

from __future__ import annotations

import asyncio
import logging
import time

import httpx

from searchlight.processing.ranking import rrf_fuse
from searchlight.search.base import SearchBackend, SearchError, SearchResult
from searchlight.search.resilience import CircuitBreaker, RequestPacer

logger = logging.getLogger("searchlight.search.native")


class NativeBackend(SearchBackend):
    """Direct HTTP search backend using httpx + lxml.

    Supports 4 modes: auto, bing (international), bing_cn (Chinese), baidu.
    No browser fingerprint impersonation — 19x faster than ddgs for Bing.
    """

    AVAILABLE_BACKENDS = ["auto", "bing", "bing_cn", "baidu", "yandex", "brave", "duckduckgo"]
    SINGLE_ENGINE_TIMEOUT = 5   # seconds per engine
    TOTAL_TIMEOUT = 20          # seconds total for native attempts
    REACHABILITY_TTL = 300      # seconds before re-checking engine connectivity

    # Engine health check targets
    _ENGINE_ENDPOINTS = {
        "bing": "https://www.bing.com",
        "baidu": "https://www.baidu.com",
        "yandex": "https://yandex.com",
        "brave": "https://search.brave.com",
        "duckduckgo": "https://html.duckduckgo.com",
    }

    def __init__(self, preferred_backend: str = "auto"):
        if preferred_backend not in self.AVAILABLE_BACKENDS:
            raise ValueError(f"Unknown backend: {preferred_backend}. Available: {self.AVAILABLE_BACKENDS}")
        self._preferred = preferred_backend
        self._current_backend = preferred_backend
        self._client: httpx.AsyncClient | None = None
        self._baidu_cookies: httpx.Cookies | None = None
        self._bing_session_established = False
        self._reachability_cache: dict[str, bool] | None = None
        self._reachability_ts: float = 0
        self._circuits = {name: CircuitBreaker() for name in self.AVAILABLE_BACKENDS if name != "auto"}
        self._pacers = {name: RequestPacer(min_interval_seconds=0.15) for name in self._circuits}

    @property
    def name(self) -> str:
        return f"native:{self._current_backend}"

    async def is_available(self) -> bool:
        return True

    async def search(self, query, max_results=10, **kwargs) -> list[SearchResult]:
        """Search with failover across native engines."""
        # Lazy probe: detect reachable engines on first search or after TTL
        if (self._reachability_cache is None or
                time.monotonic() - self._reachability_ts > self.REACHABILITY_TTL):
            self._reachability_cache = await self._probe_reachability()
            self._reachability_ts = time.monotonic()

        engines = self._build_failover_chain(query)
        tried: list[str] = []
        start = time.monotonic()

        for engine_name, engine_fn in engines:
            if time.monotonic() - start > self.TOTAL_TIMEOUT:
                break
            circuit_name = engine_name.replace("_intl", "").replace("_cn", "")
            circuit = self._circuits.get(circuit_name)
            if circuit and circuit.is_open:
                tried.append(f"{engine_name} (circuit-open)")
                continue
            self._current_backend = engine_name
            try:
                if circuit:
                    await self._pacers[circuit_name].wait()
                raw = await asyncio.wait_for(
                    engine_fn(query, max_results),
                    timeout=self.SINGLE_ENGINE_TIMEOUT,
                )
                if circuit:
                    circuit.record_success()
                return self._to_search_results(raw, engine_name)
            except asyncio.TimeoutError:
                tried.append(f"{engine_name} (timeout)")
                logger.warning(f"Native engine {engine_name} timed out")
            except Exception as e:
                if circuit:
                    circuit.record_failure()
                tried.append(f"{engine_name} ({type(e).__name__})")
                logger.warning(f"Native engine {engine_name} failed: {e}")

        raise SearchError(
            f"All native engines failed for query: {query[:50]}",
            tried_backends=tried,
        )

    async def federated_search(self, query: str, max_results: int = 10) -> list[SearchResult]:
        """Query all reachable auto-mode engines concurrently and fuse results."""
        if (self._reachability_cache is None or
                time.monotonic() - self._reachability_ts > self.REACHABILITY_TTL):
            self._reachability_cache = await self._probe_reachability()
            self._reachability_ts = time.monotonic()

        engines = self._build_failover_chain(query)

        async def _run(engine_name: str, engine_fn):
            circuit_name = engine_name.replace("_intl", "").replace("_cn", "")
            circuit = self._circuits.get(circuit_name)
            if circuit and circuit.is_open:
                return []
            try:
                if circuit:
                    await self._pacers[circuit_name].wait()
                raw = await asyncio.wait_for(engine_fn(query, max_results), timeout=self.SINGLE_ENGINE_TIMEOUT)
                if circuit:
                    circuit.record_success()
                return self._to_search_results(raw, engine_name)
            except Exception as exc:
                if circuit:
                    circuit.record_failure()
                logger.warning("Federated engine %s failed: %s", engine_name, type(exc).__name__)
                return []

        result_sets = await asyncio.gather(*[_run(name, fn) for name, fn in engines])
        fused = rrf_fuse(list(result_sets), limit=max_results)
        if not fused:
            raise SearchError("All federated engines failed or returned no results", [name for name, _ in engines])
        self._current_backend = "federated"
        return fused

    async def health_check(self) -> dict:
        """Lightweight connectivity test via httpx.head."""
        reachability = await self._probe_reachability()
        self._reachability_cache = reachability
        self._reachability_ts = time.monotonic()
        return {name: ("ok" if ok else "error: unreachable") for name, ok in reachability.items()}

    async def _probe_reachability(self) -> dict[str, bool]:
        """Concurrently test all engine endpoints for connectivity."""
        client = await self._get_client()
        results = {}

        async def _check(name: str, url: str):
            try:
                resp = await client.head(url, follow_redirects=True, timeout=3)
                results[name] = resp.status_code < 500
            except Exception:
                results[name] = False

        await asyncio.gather(*[_check(name, url) for name, url in self._ENGINE_ENDPOINTS.items()])
        return results

    def _engine_is_reachable(self, engine_name: str) -> bool:
        """Check if an engine is reachable based on cached probe results."""
        if self._reachability_cache is None:
            return True  # No probe yet, assume reachable
        # Map engine variant names to base engine name
        base = engine_name.replace("_intl", "").replace("_cn", "")
        return self._reachability_cache.get(base, True)

    def _build_failover_chain(self, query: str = "") -> list[tuple[str, callable]]:
        """Build engine priority based on language detection and reachability."""
        # Manual engine selection — no filtering (user explicitly chose)
        if self._preferred != "auto":
            engine_map = {
                "bing": ("bing_intl", self._search_bing_intl),
                "bing_cn": ("bing_cn", self._search_bing_cn),
                "baidu": ("baidu", self._search_baidu),
                "yandex": ("yandex", self._search_yandex),
                "brave": ("brave", self._search_brave),
                "duckduckgo": ("duckduckgo", self._search_duckduckgo),
            }
            return [engine_map[self._preferred]]

        # Auto mode — filter by reachability
        english_chain = [
            ("brave", self._search_brave),
            ("duckduckgo", self._search_duckduckgo),
            ("bing_intl", self._search_bing_intl),
            ("yandex", self._search_yandex),
            ("baidu", self._search_baidu),
        ]
        chinese_chain = [
            ("baidu", self._search_baidu),
            ("bing_cn", self._search_bing_cn),
        ]

        lang = self._detect_language(query)
        chain = chinese_chain if lang == "chinese" else english_chain
        return [(name, fn) for name, fn in chain if self._engine_is_reachable(name)]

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

    async def _ensure_bing_session(self):
        """Visit cn.bing.com with ensearch=1 to establish session cookies."""
        if self._bing_session_established:
            return
        client = await self._get_client()
        await client.get(
            "https://cn.bing.com/",
            params={"ensearch": "1"},
            headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        self._bing_session_established = True

    async def _search_bing_intl(self, query, max_results) -> list[dict]:
        return await self._search_bing(query, max_results, ensearch=True)

    async def _search_bing_cn(self, query, max_results) -> list[dict]:
        return await self._search_bing(query, max_results, ensearch=False)

    async def _search_bing(self, query, max_results, ensearch: bool) -> list[dict]:
        if ensearch:
            await self._ensure_bing_session()
        client = await self._get_client()
        params = {"q": query, "count": max_results}
        if ensearch:
            params["ensearch"] = "1"
            params["FORM"] = "BESBTB"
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

    # ─── Yandex Engine ──────────────────────────

    async def _search_yandex(self, query, max_results) -> list[dict]:
        """Direct Yandex search via yandex.com/search/site/."""
        import random
        client = await self._get_client()
        params = {
            "text": query,
            "web": "1",
            "searchid": str(random.randint(1000000, 9999999)),
        }
        response = await client.get(
            "https://yandex.com/search/site/",
            params=params,
            headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        return self._parse_yandex_html(response.text)

    def _parse_yandex_html(self, html: str) -> list[dict]:
        """Parse Yandex SERP HTML."""
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        containers = tree.xpath('//li[contains(@class, "serp-item")]')
        results = []
        for el in containers:
            title_parts = el.xpath('.//h3//text()')
            title = " ".join(title_parts).strip() if title_parts else ""
            if not title:
                continue
            href_els = el.xpath('.//h3//a/@href')
            url = href_els[0].strip() if href_els else ""
            if not url:
                continue
            snippet_parts = el.xpath('.//div[contains(@class, "text")]//text()')
            snippet = " ".join("".join(snippet_parts).split()).strip() if snippet_parts else ""
            results.append({"title": title, "url": url, "snippet": snippet})
        return results

    # ─── DuckDuckGo Engine ────────────────────────

    async def _search_duckduckgo(self, query, max_results) -> list[dict]:
        """Direct DuckDuckGo HTML search via POST."""
        client = await self._get_client()
        response = await client.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query, "b": "", "l": "wt-wt"},
            headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        return self._parse_duckduckgo_html(response.text)

    def _parse_duckduckgo_html(self, html: str) -> list[dict]:
        """Parse DuckDuckGo HTML SERP."""
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        containers = tree.xpath('//div[contains(@class, "body")]')
        results = []
        for el in containers:
            title_el = el.xpath('.//a[contains(@class, "result__a")]')
            if not title_el:
                continue
            url = title_el[0].get("href", "").strip()
            # Filter internal DuckDuckGo redirect URLs
            if not url or "duckduckgo.com/y.js?" in url or not url.startswith("http"):
                continue
            snippet_el = el.xpath('.//a[contains(@class, "result__snippet")]')
            snippet = " ".join("".join(snippet_el[0].xpath(".//text()")).split()).strip() if snippet_el else ""
            results.append({
                "title": " ".join("".join(title_el[0].xpath(".//text()")).split()).strip(),
                "url": url,
                "snippet": snippet,
            })
        return results

    # ─── Brave Engine ────────────────────────────

    async def _search_brave(self, query, max_results) -> list[dict]:
        """Direct Brave search via search.brave.com."""
        client = await self._get_client()
        cookies = httpx.Cookies()
        cookies.set("country", "us", domain="search.brave.com")
        cookies.set("useLocation", "0", domain="search.brave.com")
        cookies.set("safesearch", "moderate", domain="search.brave.com")
        response = await client.get(
            "https://search.brave.com/search",
            params={"q": query, "source": "web"},
            cookies=cookies,
            headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        return self._parse_brave_html(response.text)

    def _parse_brave_html(self, html: str) -> list[dict]:
        """Parse Brave SERP HTML."""
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        containers = tree.xpath('//div[@data-type="web"]')
        results = []
        for el in containers:
            href_els = el.xpath('.//a[div[contains(@class, "title")]]/@href')
            url = href_els[0].strip() if href_els else ""
            if not url:
                continue
            title_parts = el.xpath(
                './/div[(contains(@class,"title") or contains(@class,"sitename-container")) '
                'and position()=last()]//text()'
            )
            title = " ".join(title_parts).strip() if title_parts else ""
            if not title:
                continue
            snippet_parts = el.xpath('.//div[contains(@class, "snippet")]//div[contains(@class, "content")]//text()')
            snippet = " ".join("".join(snippet_parts).split()).strip() if snippet_parts else ""
            results.append({"title": title, "url": url, "snippet": snippet})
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
