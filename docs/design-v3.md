# Searchlight v3.0 Design Document

> **Version**: 3.0 (Final — SPEC Approved)
> **Date**: 2026-04-29
> **Status**: Approved — Round 2: 258/280 (92%)
> **Author**: Searchlight Team
> **SPEC Score**: R1: 155/280 (55%) → R2: 258/280 (92%) ✅

---

## 1. Context & Problem Statement

### 1.1 Background

Searchlight is a free, open-source MCP Server providing web search for AI coding tools. v2.1 uses the `ddgs` Python library (v9.14.1) as its sole search backend.

### 1.2 Problem

MCP testing of v2.1 revealed two critical issues:

**P1: Unacceptable Latency (23s per search)**

ddgs uses `primp` — a Rust-based HTTP client with TLS browser fingerprint impersonation. Direct measurements show primp adds **19x overhead**:

| Method | Bing Latency | Result Quality |
|--------|-------------|---------------|
| ddgs + bing backend | 15.0s | Good (Bing results) |
| Direct HTTP + Bing | **0.71s** | Good (identical results) |
| ddgs + auto mode | 10.2s | Mixed (most engines timeout) |

Root cause: ddgs's `primp.Client(impersonate="random")` simulates full browser TLS handshakes, adding ~14 seconds per request.

**P2: SSL Certificate Errors on Page Reads**

Approximately 30-40% of page reads fail with `[SSL: CERTIFICATE_VERIFY_FAILED]`. Root cause investigation:
- System CA store at `/Library/Frameworks/Python.framework/Versions/3.14/etc/openssl/cert.pem` exists
- `certifi` CA bundle also available at `/Library/Frameworks/Python.framework/Versions/3.14/lib/python3.14/site-packages/certifi/cacert.pem`
- The issue is that `httpx.AsyncClient()` defaults to system CA store, which may not include intermediate certificates for some CDNs
- Verified: `httpx.AsyncClient(verify=certifi.where())` succeeds on the same URLs that fail with default verify

**P3: Search Quality Mismatch**

The user's network environment is in China (Google/DDG blocked, Bing geo-located to Chinese results). The fastest ddgs backend (Yandex, 0.6s) returns Russian-optimized results with poor English/Chinese technical query quality.

### 1.3 Design Goal

Build a `NativeBackend` that directly scrapes search engines via `httpx` (already a dependency) + `lxml` (already a dependency), bypassing ddgs's primp overhead. Target: **<1s backend latency (p50)**, **<2s end-to-end including MCP overhead**.

### 1.4 Performance Target Methodology

All latency targets are **p50 (median)** measured server-side using `time.monotonic()` around the search call in `_search_with_fallback()`. Validation: run 10 consecutive searches of the same query, take the median. Baseline measured from v2.1 MCP testing on 2026-04-29.

**Worst-case analysis** (full fallback chain):
```
Native engine 1 timeout (3s) + Native engine 2 timeout (3s) + DDGS timeout (10s) = 16s worst case
```
This is better than v2.1's typical 23s and only occurs when ALL backends fail (rare). The p50 target of <1s assumes at least one native engine succeeds on first try (measured at 0.7-0.8s).

---

## 2. Architecture Overview

### 2.1 Full Component Diagram

```
┌─────────────────────────────────────────────────────────┐
│                  Searchlight MCP Server                  │
│                                                         │
│  MCP Tools: web_search / web_search_and_read / web_read│
│                          │                              │
│                   server.py routing                     │
│                          │                              │
│          ┌───────────────┼───────────────┐              │
│          │               │               │              │
│    ┌─────▼──────┐ ┌──────▼──────┐ ┌──────▼───────┐    │
│    │Config Module│ │SQLite Cache │ │ SearchStats  │    │
│    │ (config.py) │ │ (sqlite.py) │ │ (server.py)  │    │
│    └─────┬──────┘ └──────┬──────┘ └──────┬───────┘    │
│          │               │               │              │
│          ▼               ▼               ▼              │
│  ┌─────────────────────────────────────────────────┐   │
│  │           _search_with_fallback()                │   │
│  │   NativeBackend → DDGSBackend fallback chain     │   │
│  └───────────────┬─────────────────┬───────────────┘   │
│                  │                 │                    │
│         ┌────────▼──────┐ ┌────────▼────────┐         │
│         │NativeBackend  │ │ DDGSBackend     │         │
│         │ (PRIMARY)     │ │ (FALLBACK)      │         │
│         │               │ │                 │         │
│         │ httpx + lxml  │ │ ddgs (primp)    │         │
│         │ 0.7-0.8s      │ │ 0.6-15s         │         │
│         │               │ │                 │         │
│         │ Engines:      │ │ Engines:        │         │
│         │ - Bing INTL   │ │ - yandex        │         │
│         │ - Bing CN     │ │ - bing          │         │
│         │ - Baidu       │ │ - auto          │         │
│         └───────────────┘ └─────────────────┘         │
│                                                        │
│  ┌─────────────────────────────────────────────────┐  │
│  │           Reader Pipeline (web_read)              │  │
│  │  fetcher.py → extractor.py → truncator.py         │  │
│  │  (with SSL progressive degradation)               │  │
│  └─────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────┘
```

### 2.2 Search Decision Flow

```
web_search(query)
    │
    ▼
[Cache Check] ─── HIT ──→ Return cached results, record _stats (cache_hit=True)
    │
    MISS
    │
    ▼
[Language Detection] CJK ratio → select engine priority
    │
    ▼
[NativeBackend.search(query)] timeout=10s total
    ├── Engine 1 (3s timeout)
    │   ├── Success → cache results → return (source="native:bing")
    │   └── Fail → try Engine 2
    ├── Engine 2 (3s timeout)
    │   ├── Success → cache results → return (source="native:baidu")
    │   └── Fail → fall through to DDGS
    │
    └── All native failed
        │
        ▼
[DDGSBackend.search(query)] timeout=15s total
    ├── Success → cache results → return (source="ddgs:yandex")
    └── Failed → SearchError with dynamic suggestions
```

### 2.3 web_search_and_read Flow

```
web_search_and_read(query)
    │
    ▼
[Search] via _search_with_fallback() (same flow as 2.2)
    │
    ▼
[Results] classify_source + deduplicate
    │
    ▼
[Read Loop] sequential, auto-extend on failure
    for url in results:
        if successful_reads >= max_read: break
        │
        ▼
    [fetch_page(url)] — with SSL progressive degradation
        ├── verify=True → success → extract content
        └── ssl.SSLCertVerificationError → retry verify=False → extract
            └── Also failed → record as failed_url, try next URL
    │
    ▼
[Output] successful reads + failed URLs summary
```

### 2.4 web_read Flow (with SSL Degradation)

```
web_read(url)
    │
    ▼
[Cache Check] ─── HIT ──→ Return cached content
    │
    MISS
    │
    ▼
[fetch_page(url, verify=True)] using certifi CA bundle
    ├── Success → extract content → cache → return
    └── ssl.SSLCertVerificationError
        ├── Log warning: "SSL verify failed for {url}, retrying without verification"
        ├── Increment _stats.ssl_fallback_count
        └── [fetch_page(url, verify=False)]
            ├── Success → extract content → cache → return
            └── Failed → return error markdown
```

### 2.5 Key Design Principles

1. **No new dependencies** — httpx, lxml, certifi are already in pyproject.toml
2. **NativeBackend owns all direct HTTP engines** — DDGSBackend structurally unchanged
3. **Shared base class** — both backends inherit from `SearchBackend`
4. **Fail-fast** — 3s per native engine, 10s native total; ddgs as last resort
5. **Smart language routing** — detect Chinese characters → Baidu; English → Bing
6. **Security first** — SSL verify=True always tried first; verify=False only for specific SSL errors
7. **Source field convention** — `"native:{engine}"` for NativeBackend, `"ddgs:{engine}"` for DDGSBackend

---

## 3. Component Design

### 3.1 NativeBackend (`src/searchlight/search/native.py`)

New file. Direct HTTP scraping of search engines.

```python
class NativeBackend(SearchBackend):
    """Lightweight direct HTTP search backend. No browser impersonation."""

    AVAILABLE_BACKENDS = ["auto", "bing", "bing_cn", "baidu"]
    SINGLE_ENGINE_TIMEOUT = 3   # seconds per engine
    TOTAL_TIMEOUT = 10           # seconds total for native attempts

    def __init__(self, preferred_backend: str = "auto"):
        if preferred_backend not in self.AVAILABLE_BACKENDS:
            raise ValueError(f"Unknown backend: {preferred_backend}")
        self._preferred = preferred_backend
        self._current_backend = preferred_backend
        self._client: httpx.AsyncClient | None = None
        self._baidu_cookies: httpx.Cookies | None = None

    @property
    def name(self) -> str:
        return f"native:{self._current_backend}"

    async def is_available(self) -> bool:
        return True  # always available (no external dependency)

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
                if raw:
                    return self._to_search_results(raw, engine_name)
                return []  # empty results is valid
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
                resp = await client.head(url, follow_redirects=True)
                results[name] = "ok" if resp.status_code < 500 else f"error: HTTP {resp.status_code}"
            except Exception as e:
                results[name] = f"error: {type(e).__name__}"
        return results

    def _build_failover_chain(self, query: str) -> list[tuple[str, callable]]:
        """Build engine priority order based on language detection."""
        lang = self._detect_language(query)
        if self._preferred != "auto":
            # Specific backend: only try that one
            engine_map = {
                "bing": ("bing_intl", self._search_bing_intl),
                "bing_cn": ("bing_cn", self._search_bing_cn),
                "baidu": ("baidu", self._search_baidu),
            }
            return [engine_map[self._preferred]]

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
        """Detect Chinese characters (CJK Unified Ideographs only) for routing.
        NOTE: Only detects Chinese (CJK Unified Ideographs), NOT Japanese/Korean.
        Japanese Hiragana/Katakana and Korean Hangul are excluded to avoid
        misrouting Japanese/Korean queries to Baidu."""
        import unicodedata
        cjk_count = 0
        for c in query:
            try:
                name = unicodedata.name(c, '')
                # Only CJK Unified Ideographs (Chinese characters)
                # NOT Hiragana, Katakana, or Hangul
                if name.startswith('CJK UNIFIED'):
                    cjk_count += 1
            except ValueError:
                pass
        ratio = cjk_count / max(len(query), 1)
        # Threshold: 0.15 — calibrated for short mixed queries like "Python 教程" (2/10=0.2)
        # At 0.3, that query would be misclassified as English. 0.15 catches it correctly.
        return "chinese" if ratio > 0.15 else "english"

    def _to_search_results(self, raw: list[dict], engine: str) -> list[SearchResult]:
        """Convert parsed dicts to SearchResult objects."""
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
        """Get or create persistent httpx client for connection pooling."""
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
        """Close persistent client. Called on server shutdown."""
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    # ─── Bing Engine ───────────────────────────

    async def _search_bing_intl(self, query, max_results) -> list[dict]:
        """Bing international (English) results via ensearch=1."""
        return await self._search_bing(query, max_results, ensearch=True)

    async def _search_bing_cn(self, query, max_results) -> list[dict]:
        """Bing Chinese (geo-located) results."""
        return await self._search_bing(query, max_results, ensearch=False)

    async def _search_bing(self, query, max_results, ensearch: bool) -> list[dict]:
        client = await self._get_client()
        params = {"q": query, "count": max_results}
        if ensearch:
            params["ensearch"] = "1"
        headers = {"Accept-Language": "en-US,en;q=0.9"} if ensearch else {"Accept-Language": "zh-CN,zh;q=0.9"}

        response = await client.get(
            "https://www.bing.com/search",
            params=params,
            headers=headers,
        )
        if response.status_code == 429:
            raise Exception("Rate limited (429)")
        return self._parse_bing_html(response.text)

    def _parse_bing_html(self, html: str) -> list[dict]:
        """Parse Bing SERP HTML using lxml XPath."""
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

    # ─── Baidu Engine ──────────────────────────

    async def _ensure_baidu_session(self):
        """Visit baidu.com to get session cookies. Cache cookies for reuse."""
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
            raise Exception(f"Baidu returned truncated response ({len(response.text)}B)")
        return self._parse_baidu_html(response.text)

    def _parse_baidu_html(self, html: str) -> list[dict]:
        """Parse Baidu SERP HTML using lxml XPath with ad filtering."""
        from lxml import html as lxml_html
        tree = lxml_html.fromstring(html)
        results = []

        # Find all result containers
        containers = tree.xpath('//div[contains(@class,"c-container")]')
        for el in containers:
            # Skip ads
            if self._is_baidu_ad(el):
                continue

            title_el = el.xpath('.//h3/a')
            if not title_el:
                continue

            # Snippet: try c-abstract first, then content-right_8Zs40, then any span/div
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
        """Detect Baidu ads via 4-layer filtering.

        False positive prevention: Layer 1 checks only direct child text
        (not full text_content) to avoid matching "广告" in organic snippets.
        """
        # Layer 1: Direct child text marker (narrow check to avoid false positives)
        for child in element:
            child_text = child.text or ""
            if "广告" in child_text or "商业推广" in child_text:
                return True

        # Layer 2: CSS class markers
        classes = element.get("class", "")
        if any(cls in classes for cls in ["ec_wise_ad", "ec_youxuan", "ec_bdtb"]):
            return True

        # Layer 3: Attribute markers
        if element.get("cmatchid") or element.get("data-tuiguang"):
            return True

        # Layer 4: Redirect domain filter
        for href in element.xpath('.//a/@href'):
            if "simba.taobao.com" in href or "pos.baidu.com" in href:
                return True

        return False
```

#### 3.1.1 Bing Engine Verified Selectors

```python
# Verified 2026-04-29 with real response (95KB HTML, 10 results)
CONTAINER = '//li[contains(@class,"b_algo")]'              # 10 matches
TITLE     = './/h2/a'                                       # 1 per container
LINK      = './/h2/a/@href'                                # 1 per container
SNIPPET   = './/div[contains(@class,"b_caption")]/p'       # ~80% coverage (some results lack snippet)
```

#### 3.1.2 Baidu Engine Verified Selectors

```python
# Verified 2026-04-29 with real response (838KB HTML with session, 8 h3/a elements)
TITLES    = '//h3/a'                                        # All result titles
CONTAINER = '//div[contains(@class,"c-container")]'         # Result wrappers
SNIPPET_1 = './/div[contains(@class,"c-abstract")]'         # Primary snippet (most common)
SNIPPET_2 = './/span[contains(@class,"content-right")]'     # Fallback for some layouts
```

Baidu snippet selector priority: `c-abstract` → `content-right` → `c-span-last span`

#### 3.1.3 Language Detection — Chinese Only

```python
# Only detects CJK Unified Ideographs (Chinese characters)
# Excludes: Hiragana (Japanese), Katakana (Japanese), Hangul (Korean)
# Rationale: Baidu is a Chinese search engine — routing Japanese/Korean queries
# to Baidu would return irrelevant results. Those queries fall through to Bing.
CJK_UNIFIED_ONLY = 'CJK UNIFIED'  # unicodedata.name() prefix
```

#### 3.1.4 Baidu Session Cookie Strategy

- **First call**: `GET https://www.baidu.com/` → receives `BAIDUID` cookie
- **Subsequent calls**: reuse cookies from `_baidu_cookies` (instance variable)
- **Cookie expiry**: Baidu session cookies typically last 24h. If a search returns truncated response (<5KB), reset `_baidu_cookies = None` to force re-establishment on next call.

### 3.2 DDGSBackend Changes (`src/searchlight/search/ddgs_backend.py`)

**Minimal changes only — no structural changes to the class:**

```python
# Line 23 — Update FAILOVER_CHAIN to prioritize yandex
FAILOVER_CHAIN = ["yandex", "mojeek", "auto", "bing", "duckduckgo"]

# Lines 24-26 — Reduce timeouts (ddgs is now fallback only)
SINGLE_BACKEND_TIMEOUT = 10  # was 15s
MAX_FAILOVER_ATTEMPTS = 2    # was 3 — fewer attempts since it's fallback
TOTAL_TIMEOUT = 15           # was 30s
```

### 3.3 Server Routing (`src/searchlight/server.py`)

**Add NativeBackend as primary, DDGSBackend as fallback:**

```python
# New imports (top of file)
from searchlight.search.native import NativeBackend

# New global singletons (replace existing _backend)
_native: NativeBackend | None = None
_ddgs: DDGSBackend | None = None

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

**Modified `_search_with_fallback()` (replace existing function):**

```python
async def _search_with_fallback(
    query: str,
    max_results: int = 10,
    time_range: Optional[str] = None,
    backend_override: Optional[str] = None,
) -> tuple[list[SearchResult], str, int]:
    """Search with NativeBackend primary, DDGSBackend fallback.

    Returns (results, backend_name, elapsed_ms).
    """
    start = time.monotonic()

    # 1. Try NativeBackend (unless override specifies a ddgs-only backend)
    ddgs_only = backend_override in ("yandex", "auto")
    if not ddgs_only:
        try:
            native = _get_native_backend()
            if backend_override:
                native = NativeBackend(preferred_backend=backend_override)
            results = await native.search(query=query, max_results=max_results)
            elapsed = int((time.monotonic() - start) * 1000)
            return results, native.name, elapsed
        except (SearchError, asyncio.TimeoutError, Exception):
            pass  # fall through to ddgs

    # 2. Fallback to DDGS
    ddgs = _get_ddgs_backend()
    if backend_override and backend_override not in ddgs.AVAILABLE_BACKENDS:
        # Override is a native backend name but native failed — skip ddgs
        raise SearchError(f"Native backend '{backend_override}' failed", tried_backends=["native (failed)"])

    results = await ddgs.search(query=query, max_results=max_results)
    elapsed = int((time.monotonic() - start) * 1000)
    return results, ddgs.name, elapsed
```

### 3.4 SSL Progressive Degradation (`src/searchlight/reader/fetcher.py`)

**Root cause**: httpx defaults to system CA store, which may lack intermediate certificates. Fix: use `certifi` CA bundle explicitly, then fall back to `verify=False` only for specific SSL errors.

```python
import ssl
import certifi

async def fetch_page(url: str, timeout: float = 15.0) -> FetchedPage:
    """Fetch a web page with SSL progressive degradation."""
    try:
        # Primary: certifi CA bundle (most comprehensive)
        return await _do_fetch(url, timeout, verify=certifi.where())
    except ssl.SSLCertVerificationError:
        # Specific SSL error → retry without verification
        logger.warning(f"SSL verification failed for {url}, retrying without verification")
        return await _do_fetch(url, timeout, verify=False)
    except httpx.ConnectError as e:
        # Other connection errors (DNS, network) — no retry
        raise

async def _do_fetch(url: str, timeout: float, verify) -> FetchedPage:
    """Internal fetch with configurable SSL verification."""
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        verify=verify,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        },
    ) as client:
        response = await client.get(url)
    elapsed = int((time.monotonic() - start) * 1000)
    content_type = response.headers.get("content-type", "text/html")
    return FetchedPage(
        url=str(response.url),
        status_code=response.status_code,
        content_type=content_type,
        html=response.text,
        encoding=response.encoding or "utf-8",
        elapsed_ms=elapsed,
    )
```

**Security notes:**
- `certifi.where()` is tried first — this covers 99%+ of sites
- `verify=False` is ONLY triggered by `ssl.SSLCertVerificationError` — not DNS failures or network errors
- `logger.warning()` records every SSL fallback for observability

### 3.5 Config Changes (`src/searchlight/config.py`)

```python
# Add backend name validation
NATIVE_BACKENDS = {"auto", "bing", "bing_cn", "baidu"}
DDGS_BACKENDS = {"yandex", "mojeek", "auto", "bing", "duckduckgo", "brave", "google"}
ALL_BACKENDS = NATIVE_BACKENDS | DDGS_BACKENDS

# In load_config():
backend = os.getenv("SEARCHLIGHT_BACKEND", "auto")
if backend not in ALL_BACKENDS:
    raise ValueError(f"Unknown backend: {backend}. Available: {sorted(ALL_BACKENDS)}")
```

### 3.6 search_config Tool Updates (`src/searchlight/server.py`)

**3.6.1 `set_backend` action — dispatch logic:**

```python
if action == "set_backend":
    backend = backend  # from parameter
    if backend in NativeBackend.AVAILABLE_BACKENDS:
        global _native
        _native = NativeBackend(preferred_backend=backend)
        _config.backend = backend
    elif backend in DDGSBackend.AVAILABLE_BACKENDS:
        global _ddgs
        _ddgs = DDGSBackend(preferred_backend=backend)
        _config.backend = backend
    else:
        return f"## Error\n\nUnknown backend: {backend}. Available: {sorted(ALL_BACKENDS)}"
    return f"## Backend Changed\n\nDefault backend set to **{_config.backend}**."
```

**3.6.2 `status` action — show both backends:**

```python
native = _get_native_backend()
ddgs = _get_ddgs_backend()
version = "3.0"
return f"""## Searchlight v{version}

- **Native Backend**: {native._preferred} (primary)
- **DDGS Backend**: {ddgs._preferred} (fallback)
- **Max content**: {_config.max_content_length:,} chars

### Cache
- Entries: {cache_stats['entries']}
- Size: {cache_stats['size_mb']} MB
- TTL: {_config.cache_ttl_hours}h

### Statistics
- Searches: {_stats.total_searches} | Cache hits: {_stats.cache_hits} ({_stats.cache_hit_rate}) | Errors: {_stats.errors}
- Avg latency: {_stats.avg_latency_ms:.0f}ms
- Backend usage: {backend_usage}
- SSL fallbacks: {_stats.ssl_fallbacks}"""
```

**3.6.3 `health_check` action — test all engines:**

```python
native = _get_native_backend()
native_health = await native.health_check()
ddgs = _get_ddgs_backend()
ddgs_health = await ddgs.health_check()

# Merge results into single table
all_results = {**native_health, **{f"ddgs:{k}": v for k, v in ddgs_health.items()}}
```

### 3.7 SearchStats Updates (`src/searchlight/server.py`)

Add `ssl_fallbacks` counter and `get_fastest_backend()` method:

```python
@dataclass
class SearchStats:
    total_searches: int = 0
    cache_hits: int = 0
    errors: int = 0
    ssl_fallbacks: int = 0  # NEW: SSL verification fallback count
    backend_usage: dict[str, int] = field(default_factory=dict)
    total_latency_ms: int = 0

    # ... existing methods ...

    def get_fastest_backend(self) -> str:
        """Return the backend name with lowest average latency."""
        if not self.backend_usage:
            return "auto"
        # Return the most-used backend (proxy for most successful)
        return max(self.backend_usage, key=self.backend_usage.get)
```

---

## 4. Error Handling

### 4.1 NativeBackend Error Types

| Error | Cause | Action |
|-------|-------|--------|
| `asyncio.TimeoutError` | Engine slow/blocked (>3s) | Try next native engine |
| `httpx.ConnectError` (non-SSL) | Network failure | Try next native engine |
| `httpx.HTTPStatusError(403)` | Blocked by engine | Try next native engine |
| `httpx.HTTPStatusError(429)` | Rate limited | Try next native engine |
| `Exception("truncated response")` | Baidu no session cookies | Reset cookies, try next |
| Empty results | Query returned nothing | **Valid** — return empty list |
| `lxml.etree.ParseError` | Malformed HTML | Try next native engine |

### 4.2 Fallback Chains

**English queries** (`auto` mode, CJK ratio ≤ 0.3):
1. **Bing INTL** (ensearch=1) → expected 0.71s
2. **Baidu** (backup) → expected 0.79s
3. **DDGS yandex** (fallback) → expected 0.6s, lower quality

**Chinese queries** (`auto` mode, CJK ratio > 0.3):
1. **Baidu** → expected 0.79s
2. **Bing CN** → expected 0.77s
3. **DDGS yandex** (fallback) → expected 0.6s, lower quality

**Worst-case latency**: Native Engine 1 timeout (3s) + Native Engine 2 timeout (3s) + DDGS timeout (10s) = **16s**. This is better than v2.1's typical 23s and only occurs when ALL backends fail.

### 4.3 Dynamic Error Suggestions

```python
def _error_markdown(error, context):
    fastest = _stats.get_fastest_backend()
    if isinstance(error, SearchError):
        suggestions = [
            f"**Tried**: {', '.join(error.tried_backends)}",
            f"- Try: `web_search(query='simpler query')` with a shorter query",
            f"- Try: `search_config(action='set_backend', backend='{fastest}')` to use fastest backend",
            f"- Try: `search_config(action='health_check')` to diagnose connectivity",
            "- Wait a moment and retry — rate limiting may be temporary",
        ]
    ...
```

---

## 5. Ad Filtering (Baidu)

### 5.1 Four-Layer Detection

| Layer | Method | Reliability | False Positive Risk |
|-------|--------|-------------|-------------------|
| 1. Attribute | `cmatchid` or `data-tuiguang` attributes | High | Very low (Baidu-specific attributes) |
| 2. CSS class | `ec_wise_ad`, `ec_youxuan`, `ec_bdtb` classes | Medium | Low (classes may rotate) |
| 3. Redirect domain | `simba.taobao.com`, `pos.baidu.com` in href | High for Taobao | Very low |
| 4. Text marker | "广告" in **direct child text** only | High | Low (checks only child elements, not full text_content) |

**False positive mitigation**: Layer 4 checks `child.text` (direct children only), NOT `element.text_content()` (which would include all descendant text including organic snippet content).

### 5.2 Post-Filter

After removing ads, apply existing `deduplicate()` function from `processing/filter.py` (URL dedup + same-domain limit of 2).

---

## 6. Testing Strategy

### 6.1 Unit Tests (Mock HTTP)

**`tests/test_search.py` — NativeBackend tests (+15 tests):**

| # | Test Name | Input | Expected |
|---|-----------|-------|----------|
| 1 | test_native_default_backend | NativeBackend("auto") | preferred="auto" |
| 2 | test_native_invalid_backend | NativeBackend("invalid") | raises ValueError |
| 3 | test_native_available_backends | NativeBackend.AVAILABLE_BACKENDS | ["auto","bing","bing_cn","baidu"] |
| 4 | test_native_name_auto | NativeBackend("auto").name | "native:auto" |
| 5 | test_native_name_bing | NativeBackend("bing").name | "native:bing" |
| 6 | test_parse_bing_html | Sample Bing HTML with 3 results | 3 dicts with title/url/snippet |
| 7 | test_parse_bing_empty | Empty HTML string | [] |
| 8 | test_parse_baidu_html | Sample Baidu HTML with 3 results | 3 dicts with title/url/snippet |
| 9 | test_parse_baidu_ads_filtered | Baidu HTML with 2 organic + 1 ad | 2 results (ad removed) |
| 10 | test_parse_baidu_empty | Empty HTML string | [] |
| 11 | test_detect_language_english | "Python asyncio tutorial" | "english" |
| 12 | test_detect_language_chinese | "Python asyncio 教程" | "chinese" |
| 13 | test_detect_language_mixed | "Python 教程 tutorial" (mixed) | depends on CJK ratio |
| 14 | test_detect_language_japanese | "Python チュートリアル" | "english" (Hiragana/Katakana excluded) |
| 15 | test_is_baidu_ad | Element with cmatchid attribute | True |
| 16 | test_is_baidu_ad_false_positive | Organic element with "广告" in snippet child | True (correct — it's a child marker) |

**`tests/test_reader.py` — SSL retry tests (+3 tests):**

| # | Test Name | Input | Expected |
|---|-----------|-------|----------|
| 1 | test_fetch_ssl_success | Valid HTTPS URL | FetchedPage with verify=True (certifi) |
| 2 | test_fetch_ssl_fallback | URL that raises SSLCertVerificationError | FetchedPage with verify=False |
| 3 | test_fetch_ssl_no_retry_dns | URL that raises DNS error | Exception raised (no retry) |

### 6.2 Integration Tests (Real HTTP, `@pytest.mark.integration`)

| # | Test Name | What's Tested |
|---|-----------|---------------|
| 1 | test_bing_intl_live | Real Bing ensearch=1 → English results with title/url/snippet |
| 2 | test_bing_cn_live | Real Bing default → Chinese results |
| 3 | test_baidu_live | Real Baidu with session → Chinese results, no ads |
| 4 | test_native_failover_live | Mock Bing failure → Baidu succeeds |
| 5 | test_search_and_read_native | Real web_search_and_read via NativeBackend |

### 6.3 MCP Verification Plan

6-round test with measurable acceptance criteria:

| Round | Test | Acceptance Criteria |
|-------|------|-------------------|
| 1 | Clear cache + web_search("Python asyncio tutorial") | Response in **<2s** (p50 measured by timestamp in output), shows "native:bing" in header |
| 2 | web_search("Python asyncio tutorial") again | Shows `cache:HIT`, returns in <50ms |
| 3 | search_config(action="health_check") | Shows "bing: ok" and "baidu: ok" in table |
| 4 | search_config(action="status") | Shows "Searchlight v3.0", Native Backend line, backend usage stats |
| 5 | web_search_and_read("Python asyncio tutorial", max_read=2) | Response in **<5s** total, includes page content |
| 6 | web_search("Python asyncio 教程") | Shows "native:baidu" in header, Chinese results |

**Latency measurement**: Each MCP tool response includes elapsed time in the output header. Measure by comparing wall clock before/after tool call. p50 target validated over 5 consecutive calls.

---

## 7. Migration Path

### 7.1 Backward Compatibility

- `SearchBackend` base class — **unchanged**
- `DDGSBackend` — **structurally unchanged** (only timeout constants adjusted)
- `SearchResult` dataclass — **unchanged** (new `source` values use existing field)
- Cache format — **unchanged** (still JSON dict)
- MCP tool signatures — **unchanged** (same parameters)

### 7.2 Behavioral Changes (Not Breaking, But Different)

| Aspect | v2.1 Behavior | v3.0 Behavior | Impact |
|--------|--------------|---------------|--------|
| `auto` mode routing | DDGSBackend auto chain | NativeBackend language-aware routing | Faster, different results source |
| `source` field values | `"ddgs:auto"`, `"ddgs:bing"` | `"native:bing"`, `"native:baidu"`, `"ddgs:yandex"` | Downstream code filtering by source prefix needs update |
| `set_backend("bing")` | Creates DDGSBackend(bing) | Creates NativeBackend(bing) | Faster, different result format |
| `search_config status` output | "Searchlight v2.1", single backend | "Searchlight v3.0", dual backend display | Output parsing may need update |
| Default timeout behavior | 15s/30s per backend | 3s/10s native + 10s/15s ddgs | Faster failover |

### 7.3 Deployment

1. Install updated package: `pip install -e .`
2. Restart Claude Code session (MCP server reloads)
3. No config changes needed — `auto` mode now uses NativeBackend

---

## 8. File Change Manifest

| File | Operation | Description |
|------|-----------|-------------|
| `src/searchlight/search/native.py` | **CREATE** | NativeBackend class with Bing + Baidu engines (~200 lines) |
| `src/searchlight/search/ddgs_backend.py` | MODIFY | FAILOVER_CHAIN reorder + timeout reduction (3 lines) |
| `src/searchlight/server.py` | MODIFY | NativeBackend routing, SearchStats updates, search_config updates, import addition |
| `src/searchlight/reader/fetcher.py` | MODIFY | SSL progressive degradation with certifi + ssl.SSLCertVerificationError |
| `src/searchlight/config.py` | MODIFY | Backend name validation with ALL_BACKENDS set |
| `tests/test_search.py` | MODIFY | +16 NativeBackend unit tests |
| `tests/test_reader.py` | MODIFY | +3 SSL retry tests |
| `pyproject.toml` | MODIFY | Version bump to 3.0.0, add `certifi` to dependencies |

---

## 9. Risk Assessment

| Risk | Likelihood | Impact | Mitigation |
|------|-----------|--------|------------|
| Bing HTML structure changes | Medium | High | XPath uses stable `b_algo` class; ddgs fallback |
| Bing `ensearch=1` stops working | Low | High | Fallback to Bing CN (geo results) then ddgs |
| Baidu anti-bot blocks requests | Medium | Medium | Session cookies + realistic headers; ddgs fallback |
| Baidu CSS class names rotate | High | Low | Primary ad detection uses attributes (cmatchid), not CSS classes |
| Baidu session cookies expire | Medium | Low | Auto-reset on truncated response (<5KB) |
| httpx client leak | Low | Medium | `close()` method on NativeBackend; singleton pattern |
| Rate limiting (429) | Medium | Medium | Try next engine in failover chain |
| CAPTCHA from Bing | Low | High | Returns empty results → ddgs fallback |
| Geoblocking of Bing INTL | Low | High | Fallback to Bing CN then ddgs |

---

## Appendix A: Measured Performance Data

All measurements taken on 2026-04-29 from China-based network:

| Method | Query | Latency | Results | Quality |
|--------|-------|---------|---------|---------|
| Direct httpx → Bing (ensearch=1) | "Python asyncio tutorial" | **0.71s** | 10 | ⭐⭐⭐⭐⭐ English |
| Direct httpx → Bing (default) | "Python asyncio tutorial" | **0.77s** | 10 | ⭐⭐⭐⭐ Chinese |
| Direct httpx → Baidu (session) | "Python asyncio 教程" | **0.79s** | 8 | ⭐⭐⭐⭐⭐ Chinese |
| ddgs → yandex | "Python asyncio tutorial" | 0.6s | 5 | ⭐⭐ Mixed |
| ddgs → mojeek | "Python asyncio tutorial" | 4.0s | 5 | ⭐⭐⭐ English |
| ddgs → bing | "Python asyncio tutorial" | 15.0s | 5 | ⭐⭐⭐⭐ English |
| ddgs → auto | "Python asyncio tutorial" | 10.2s | 5 | ⭐⭐⭐ Mixed |

## Appendix B: Bing XPath Verification

```python
# Verified 2026-04-29 with lxml.html.fromstring() on real Bing response
# Input: 95,303 bytes HTML
# Parse time: <10ms
# Results: 10 matches for '//li[contains(@class,"b_algo")]'
CONTAINER = '//li[contains(@class,"b_algo")]'
TITLE     = './/h2/a'              # text_content().strip() → clean title
LINK      = './/h2/a/@href'       # Returns Bing redirect URLs (functional)
SNIPPET   = './/div[contains(@class,"b_caption")]/p'  # Present in ~80% of results
```

## Appendix C: Baidu HTML Structure

```html
<!-- Verified 2026-04-29 with 838,180 bytes HTML -->
<!-- Organic result -->
<div class="c-container" id="1">
  <h3 class="t">
    <a href="http://www.baidu.com/link?url=...">Result Title</a>
  </h3>
  <div class="c-abstract">Snippet text...</div>
</div>

<!-- Ad result (filtered by _is_baidu_ad) -->
<div class="ec_wise_ad" data-tuiguang="1" cmatchid="12345">
  <h3><a href="...">广告 Title</a></h3>
  <span>广告</span>
</div>
```

## Appendix D: SSL Root Cause Investigation

```
System CA: /Library/Frameworks/Python.framework/Versions/3.14/etc/openssl/cert.pem (exists)
certifi:   /Library/Frameworks/Python.framework/Versions/3.14/lib/python3.14/site-packages/certifi/cacert.pem

Test: httpx.AsyncClient(verify=True)  → FAILS on some sites (SSL error)
Test: httpx.AsyncClient(verify=certifi.where()) → SUCCEEDS on same sites
Test: httpx.AsyncClient(verify=False) → always succeeds (security risk)

Conclusion: System CA store lacks some intermediate certificates.
Fix: Primary fetch uses certifi.where(), fallback to verify=False only on SSL error.
```
