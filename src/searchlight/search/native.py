"""Lightweight direct HTTP search backend. No browser impersonation."""

from __future__ import annotations

import asyncio
import contextvars
import logging
import os
import re
import time
from urllib.parse import urlsplit

import httpx

from searchlight.processing.ranking import rrf_fuse
from searchlight.search.base import SearchBackend, SearchError, SearchResult
from searchlight.search.providers import ProviderBackend
from searchlight.search.resilience import CircuitBreaker, RequestPacer, resilience_metrics

logger = logging.getLogger("searchlight.search.native")
_ACTIVE_LANGUAGE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "searchlight_active_language", default=None
)
_ACTIVE_TIME_RANGE: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "searchlight_active_time_range", default=None
)


def _normalize_language(language: str | None) -> str | None:
    """Accept a conservative BCP-47-like language tag for provider headers."""
    if not language:
        return None
    value = language.strip().lower()
    if not re.fullmatch(r"[a-z]{2,8}(?:-[a-z]{2,8})?", value):
        return None
    return value


def _normalize_time_range(time_range: str | None) -> str | None:
    """Accept the public MCP recency values used by provider adapters."""
    if not time_range:
        return None
    value = time_range.strip().lower()
    return value if value in {"day", "week", "month", "year"} else None


class NativeBackend(SearchBackend):
    """Direct HTTP search backend using httpx + lxml.

    Supports 4 modes: auto, bing (international), bing_cn (Chinese), baidu.
    No browser fingerprint impersonation — 19x faster than ddgs for Bing.
    """

    AVAILABLE_BACKENDS = [
        "auto", "bing", "bing_cn", "baidu", "yandex", "brave", "duckduckgo",
        "google_cse", "searxng",
        "tavily", "exa", "serper", "serpapi", "brave_api", "jina", "linkup", "kagi", "firecrawl", "perplexity",
        "parallel", "langsearch", "tinyfish", "keenable", "open-websearch", "agent-search", "jiro",
    ]
    SINGLE_ENGINE_TIMEOUT = 5   # seconds per engine
    TOTAL_TIMEOUT = 20          # seconds total for native attempts
    REACHABILITY_TTL = 300      # seconds before re-checking engine connectivity
    MAX_CONCURRENCY = 4         # bounded federation fan-out

    # Engine health check targets
    _ENGINE_ENDPOINTS = {
        "bing": "https://www.bing.com",
        "baidu": "https://www.baidu.com",
        "yandex": "https://yandex.com",
        "brave": "https://search.brave.com",
        "duckduckgo": "https://html.duckduckgo.com",
        "google_cse": "https://www.googleapis.com",
    }

    def __init__(self, preferred_backend: str = "auto"):
        if preferred_backend not in self.AVAILABLE_BACKENDS:
            raise ValueError(f"Unknown backend: {preferred_backend}. Available: {self.AVAILABLE_BACKENDS}")
        self._preferred = preferred_backend
        self._current_backend = preferred_backend
        self._client: httpx.AsyncClient | None = None
        self._baidu_cookies: httpx.Cookies | None = None
        self._bing_session_established = False
        self._providers = ProviderBackend()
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
        language = _normalize_language(kwargs.get("language"))
        time_range = _normalize_time_range(kwargs.get("time_range"))
        # Lazy probe: detect reachable engines on first search or after TTL
        if (self._reachability_cache is None or
                time.monotonic() - self._reachability_ts > self.REACHABILITY_TTL):
            self._reachability_cache = await self._probe_reachability()
            self._reachability_ts = time.monotonic()

        engines = self._build_failover_chain(query, language=language)
        tried: list[str] = []
        start = time.monotonic()
        deadline = start + self.TOTAL_TIMEOUT

        for engine_name, engine_fn in engines:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            circuit_name = engine_name.replace("_intl", "").replace("_cn", "")
            circuit = self._circuits.get(circuit_name)
            if circuit and circuit.is_open:
                resilience_metrics.record("circuit_open")
                tried.append(f"{engine_name} (circuit-open)")
                continue
            self._current_backend = engine_name
            try:
                resilience_metrics.record("attempt")
                if circuit:
                    await asyncio.wait_for(self._pacers[circuit_name].wait(), timeout=remaining)
                raw = await asyncio.wait_for(
                    self._invoke_engine(engine_fn, query, max_results, language, time_range),
                    timeout=min(self.SINGLE_ENGINE_TIMEOUT, remaining),
                )
                if circuit:
                    circuit.record_success()
                return self._to_search_results(raw, engine_name)
            except asyncio.TimeoutError:
                resilience_metrics.record("timeout")
                tried.append(f"{engine_name} (timeout)")
                logger.warning(f"Native engine {engine_name} timed out")
            except Exception as e:
                resilience_metrics.record("failure")
                if circuit:
                    circuit.record_failure()
                tried.append(f"{engine_name} ({type(e).__name__})")
                logger.warning(f"Native engine {engine_name} failed: {e}")

        kind = "timeout" if tried and all("timeout" in item for item in tried) else "upstream"
        raise SearchError(
            f"All native engines failed for query: {query[:50]}",
            tried_backends=tried,
            kind=kind,
        )

    async def federated_search(
        self,
        query: str,
        max_results: int = 10,
        language: str | None = None,
        time_range: str | None = None,
    ) -> list[SearchResult]:
        """Query all reachable auto-mode engines concurrently and fuse results."""
        language = _normalize_language(language)
        time_range = _normalize_time_range(time_range)
        if (self._reachability_cache is None or
                time.monotonic() - self._reachability_ts > self.REACHABILITY_TTL):
            self._reachability_cache = await self._probe_reachability()
            self._reachability_ts = time.monotonic()

        engines = self._build_failover_chain(query, language=language)
        deadline = time.monotonic() + self.TOTAL_TIMEOUT
        semaphore = asyncio.Semaphore(self.MAX_CONCURRENCY)

        async def _run(engine_name: str, engine_fn):
            async with semaphore:
                circuit_name = engine_name.replace("_intl", "").replace("_cn", "")
                circuit = self._circuits.get(circuit_name)
                if circuit and circuit.is_open:
                    resilience_metrics.record("circuit_open")
                    return []
                try:
                    resilience_metrics.record("attempt")
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        return []
                    if circuit:
                        await asyncio.wait_for(self._pacers[circuit_name].wait(), timeout=remaining)
                    raw = await asyncio.wait_for(
                        self._invoke_engine(engine_fn, query, max_results, language, time_range),
                        timeout=min(self.SINGLE_ENGINE_TIMEOUT, remaining),
                    )
                    if circuit:
                        circuit.record_success()
                    return self._to_search_results(raw, engine_name)
                except asyncio.TimeoutError:
                    resilience_metrics.record("timeout")
                    if circuit:
                        circuit.record_failure()
                    logger.warning("Federated engine %s timed out", engine_name)
                    return []
                except Exception as exc:
                    resilience_metrics.record("failure")
                    if circuit:
                        circuit.record_failure()
                    logger.warning("Federated engine %s failed: %s", engine_name, type(exc).__name__)
                    return []

        remaining = max(0.001, deadline - time.monotonic())
        try:
            result_sets = await asyncio.wait_for(
                asyncio.gather(*[_run(name, fn) for name, fn in engines]),
                timeout=remaining,
            )
        except asyncio.TimeoutError as exc:
            resilience_metrics.record("timeout")
            raise SearchError(
                "Federated search exceeded total timeout",
                [name for name, _ in engines],
                kind="timeout",
            ) from exc
        fused = rrf_fuse(list(result_sets), limit=max_results)
        if not fused:
            raise SearchError(
                "All federated engines failed or returned no results",
                [name for name, _ in engines],
                kind="empty",
            )
        self._current_backend = "federated" if self._preferred == "auto" else engines[0][0]
        return fused

    @staticmethod
    async def _invoke_engine(
        engine_fn,
        query: str,
        max_results: int,
        language: str | None,
        time_range: str | None = None,
    ):
        language = _normalize_language(language)
        time_range = _normalize_time_range(time_range)
        language_token = _ACTIVE_LANGUAGE.set(language)
        time_token = _ACTIVE_TIME_RANGE.set(time_range)
        try:
            return await engine_fn(query, max_results)
        finally:
            _ACTIVE_TIME_RANGE.reset(time_token)
            _ACTIVE_LANGUAGE.reset(language_token)

    @staticmethod
    def _language_headers(default: str = "en-US,en;q=0.9") -> dict[str, str]:
        language = _ACTIVE_LANGUAGE.get()
        if not language:
            return {"Accept-Language": default}
        fallback = default.split(",", 1)[0]
        return {"Accept-Language": f"{language},{fallback};q=0.7"}

    @staticmethod
    def _time_range_value() -> str | None:
        return _ACTIVE_TIME_RANGE.get()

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

        endpoints = self._engine_endpoints()
        if self._preferred != "auto":
            selected = "bing" if self._preferred == "bing" else self._preferred
            endpoints = {selected: endpoints[selected]} if selected in endpoints else {}
        await asyncio.gather(*[_check(name, url) for name, url in endpoints.items()])
        return results

    def _engine_endpoints(self) -> dict[str, str]:
        """Return public probes plus the optional configured SearXNG endpoint."""
        endpoints = dict(self._ENGINE_ENDPOINTS)
        endpoint = self._searxng_endpoint()
        if endpoint:
            endpoints["searxng"] = endpoint
        return endpoints

    def _engine_is_reachable(self, engine_name: str) -> bool:
        """Check if an engine is reachable based on cached probe results."""
        if self._reachability_cache is None:
            return True  # No probe yet, assume reachable
        # Map engine variant names to base engine name
        base = engine_name.replace("_intl", "").replace("_cn", "")
        return self._reachability_cache.get(base, True)

    def _build_failover_chain(
        self, query: str = "", *, language: str | None = None
    ) -> list[tuple[str, callable]]:
        """Build engine priority from explicit language, detection, and reachability."""
        # Manual engine selection — no filtering (user explicitly chose)
        if self._preferred != "auto":
            engine_map = {
                "bing": ("bing_intl", self._search_bing_intl),
                "bing_cn": ("bing_cn", self._search_bing_cn),
                "baidu": ("baidu", self._search_baidu),
                "yandex": ("yandex", self._search_yandex),
                "brave": ("brave", self._search_brave),
                "duckduckgo": ("duckduckgo", self._search_duckduckgo),
                "google_cse": ("google_cse", self._search_google_cse),
                "searxng": ("searxng", self._search_searxng),
                "tavily": ("tavily", self._search_tavily),
                "exa": ("exa", self._search_exa),
                "serper": ("serper", self._search_serper),
                "serpapi": ("serpapi", self._search_serpapi),
                "brave_api": ("brave_api", self._search_brave_api),
                "jina": ("jina", self._search_jina),
                "linkup": ("linkup", self._search_linkup),
                "kagi": ("kagi", self._search_kagi),
                "firecrawl": ("firecrawl", self._search_firecrawl),
                "perplexity": ("perplexity", self._search_perplexity),
                "parallel": ("parallel", self._search_parallel),
                "langsearch": ("langsearch", self._search_langsearch),
                "tinyfish": ("tinyfish", self._search_tinyfish),
                "keenable": ("keenable", self._search_keenable),
                "open-websearch": ("open-websearch", self._search_open_websearch),
                "agent-search": ("agent-search", self._search_agent_search),
                "jiro": ("jiro", self._search_jiro),
            }
            return [engine_map[self._preferred]]

        # Auto mode — filter by reachability
        english_chain = [
            ("google_cse", self._search_google_cse),
            ("searxng", self._search_searxng),
            ("tavily", self._search_tavily),
            ("exa", self._search_exa),
            ("serper", self._search_serper),
            ("serpapi", self._search_serpapi),
            ("brave_api", self._search_brave_api),
            ("jina", self._search_jina),
            ("linkup", self._search_linkup),
            ("kagi", self._search_kagi),
            ("firecrawl", self._search_firecrawl),
            ("perplexity", self._search_perplexity),
            ("parallel", self._search_parallel),
            ("langsearch", self._search_langsearch),
            ("tinyfish", self._search_tinyfish),
            ("keenable", self._search_keenable),
            ("open-websearch", self._search_open_websearch),
            ("agent-search", self._search_agent_search),
            ("jiro", self._search_jiro),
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

        # An explicit BCP-47 language is authoritative even when the query
        # text itself is transliterated or written in a shared script.
        if language:
            lang = "chinese" if language.split("-", 1)[0] == "zh" else "english"
        else:
            lang = self._detect_language(query)
        chain = chinese_chain if lang == "chinese" else english_chain
        return [
            (name, fn)
            for name, fn in chain
            if (name != "google_cse" or self._google_cse_configured())
            and (name != "searxng" or self._searxng_endpoint())
            and (
                name not in {
                    "tavily", "exa", "serper", "serpapi", "brave_api", "jina", "linkup", "kagi",
                    "firecrawl", "perplexity", "parallel", "langsearch", "tinyfish",
                    "keenable", "open-websearch", "agent-search", "jiro",
                }
                or self._licensed_provider_enabled(name)
            )
            and self._engine_is_reachable(name)
        ]

    @staticmethod
    def _google_cse_configured() -> bool:
        return bool(os.getenv("GOOGLE_CSE_API_KEY") and os.getenv("GOOGLE_CSE_CX"))

    @staticmethod
    def _licensed_provider_enabled(provider: str) -> bool:
        """Require an explicit allowlist before auto-using billable APIs."""
        enabled = {
            item.strip().lower()
            for item in os.getenv("SEARCHLIGHT_LICENSED_PROVIDERS", "").split(",")
            if item.strip()
        }
        return provider in enabled and ProviderBackend.configured(provider)

    @staticmethod
    def _searxng_endpoint() -> str | None:
        """Return a configured SearXNG URL without accepting embedded credentials."""
        raw = os.getenv("SEARXNG_URL", "").strip().rstrip("/")
        if not raw:
            return None
        parsed = urlsplit(raw)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("SEARXNG_URL must be an http(s) URL")
        if parsed.username or parsed.password:
            raise ValueError("SEARXNG_URL must not contain credentials")
        return raw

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
            headers=self._language_headers(),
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
        headers = self._language_headers("en-US,en;q=0.9" if ensearch else "zh-CN,zh;q=0.9")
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
            headers=self._language_headers(),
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
        data = {"q": query, "b": "", "l": "wt-wt"}
        if self._time_range_value():
            data["df"] = self._time_range_value()
        response = await client.post(
            "https://html.duckduckgo.com/html/",
            data=data,
            headers=self._language_headers(),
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

    async def _search_google_cse(self, query, max_results) -> list[dict]:
        """Search through the official Google Custom Search JSON API."""
        if not self._google_cse_configured():
            return []
        client = await self._get_client()
        params = {
            "key": os.environ["GOOGLE_CSE_API_KEY"],
            "cx": os.environ["GOOGLE_CSE_CX"],
            "q": query,
            "num": min(max_results, 10),
        }
        if self._time_range_value():
            params["dateRestrict"] = {
                "day": "d1",
                "week": "w1",
                "month": "m1",
                "year": "y1",
            }[self._time_range_value()]
        response = await client.get(
            os.getenv("GOOGLE_CSE_SEARCH_ENDPOINT") or "https://www.googleapis.com/customsearch/v1",
            params=params,
            headers=self._language_headers(),
        )
        response.raise_for_status()
        items = response.json().get("items", [])
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("link", ""),
                "snippet": item.get("snippet", ""),
            }
            for item in items[:max_results]
            if isinstance(item, dict) and item.get("link")
        ]

    async def _search_searxng(self, query, max_results, categories: str = "general") -> list[dict]:
        """Search an operator-configured SearXNG instance through its JSON API."""
        endpoint = self._searxng_endpoint()
        if not endpoint:
            raise RuntimeError("SEARXNG_URL is not configured")
        if not endpoint.endswith("/search"):
            endpoint += "/search"
        params: dict[str, str | int] = {
            "q": query,
            "format": "json",
            "categories": categories,
        }
        language = _ACTIVE_LANGUAGE.get()
        if language:
            params["language"] = language
        time_range = _ACTIVE_TIME_RANGE.get()
        if time_range:
            params["time_range"] = time_range
        client = await self._get_client()
        response = await client.get(endpoint, params=params)
        response.raise_for_status()
        payload = response.json()
        results: list[dict] = []
        for item in payload.get("results", []):
            url = item.get("url")
            if not url:
                continue
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": url,
                    "snippet": item.get("content", "") or item.get("snippet", ""),
                    "date": item.get("publishedDate"),
                }
            )
        return results[:max_results]

    async def search_onion(self, query: str, max_results: int = 10, language: str | None = None) -> list[SearchResult]:
        """Search public onion indexes exposed by a configured SearXNG instance."""
        language = _normalize_language(language)
        raw = await self._invoke_engine(
            lambda text, limit: self._search_searxng(text, limit, categories="onions"),
            query,
            max_results,
            language,
        )
        return self._to_search_results(raw, "searxng:onions")

    async def _search_tavily(self, query, max_results) -> list[dict]:
        return await self._providers.search(
            "tavily", query, max_results,
            language=_ACTIVE_LANGUAGE.get(), time_range=_ACTIVE_TIME_RANGE.get(),
        )

    async def _search_exa(self, query, max_results) -> list[dict]:
        return await self._providers.search("exa", query, max_results)

    async def _search_serper(self, query, max_results) -> list[dict]:
        return await self._providers.search(
            "serper", query, max_results, time_range=_ACTIVE_TIME_RANGE.get()
        )

    async def _search_serpapi(self, query, max_results) -> list[dict]:
        return await self._providers.search(
            "serpapi", query, max_results, time_range=_ACTIVE_TIME_RANGE.get()
        )

    async def _search_brave_api(self, query, max_results) -> list[dict]:
        return await self._providers.search(
            "brave_api", query, max_results,
            language=_ACTIVE_LANGUAGE.get(), time_range=_ACTIVE_TIME_RANGE.get(),
        )

    async def _search_jina(self, query, max_results) -> list[dict]:
        return await self._providers.search("jina", query, max_results)

    async def _search_linkup(self, query, max_results) -> list[dict]:
        return await self._providers.search("linkup", query, max_results)

    async def _search_kagi(self, query, max_results) -> list[dict]:
        return await self._providers.search("kagi", query, max_results)

    async def _search_firecrawl(self, query, max_results) -> list[dict]:
        return await self._providers.search("firecrawl", query, max_results)

    async def _search_perplexity(self, query, max_results) -> list[dict]:
        return await self._providers.search("perplexity", query, max_results)

    async def _search_parallel(self, query, max_results) -> list[dict]:
        return await self._providers.search("parallel", query, max_results)

    async def _search_langsearch(self, query, max_results) -> list[dict]:
        return await self._providers.search("langsearch", query, max_results)

    async def _search_tinyfish(self, query, max_results) -> list[dict]:
        return await self._providers.search("tinyfish", query, max_results)

    async def _search_keenable(self, query, max_results) -> list[dict]:
        return await self._providers.search("keenable", query, max_results)

    async def _search_open_websearch(self, query, max_results) -> list[dict]:
        return await self._providers.search("open-websearch", query, max_results)

    async def _search_agent_search(self, query, max_results) -> list[dict]:
        return await self._providers.search("agent-search", query, max_results)

    async def _search_jiro(self, query, max_results) -> list[dict]:
        return await self._providers.search("jiro", query, max_results)

    # ─── Brave Engine ────────────────────────────

    async def _search_brave(self, query, max_results) -> list[dict]:
        """Direct Brave search via search.brave.com."""
        client = await self._get_client()
        cookies = httpx.Cookies()
        cookies.set("country", "us", domain="search.brave.com")
        cookies.set("useLocation", "0", domain="search.brave.com")
        cookies.set("safesearch", "moderate", domain="search.brave.com")
        params = {"q": query, "source": "web"}
        if self._time_range_value():
            params["time"] = self._time_range_value()
        response = await client.get(
            "https://search.brave.com/search",
            params=params,
            cookies=cookies,
            headers=self._language_headers(),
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
            headers=self._language_headers("zh-CN,zh;q=0.9"),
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
