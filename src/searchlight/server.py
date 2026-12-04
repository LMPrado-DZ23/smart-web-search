"""FastMCP Server for Searchlight v4.0 — web search MCP tools powered by native HTTP."""

from __future__ import annotations

import asyncio
import json
import logging
import multiprocessing
import os
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

from mcp.server.fastmcp import FastMCP

from searchlight.access.config import build_access_config
from searchlight.access.detector import detect
from searchlight.access.metrics import access_metrics
from searchlight.access.verdict import AccessBlockedError
from searchlight.cache.sqlite import SearchCache, normalize_cache_url
from searchlight.config import SearchlightConfig, load_config
from searchlight.processing.evidence import extractive_answer
from searchlight.processing.pipeline import postprocess
from searchlight.processing.truncator import truncate_content, truncate_markdown
from searchlight.reader.extractor import extract_content
from searchlight.reader.fetcher import fetch_page, fetch_via_jina, is_onion_url, is_valid_url
from searchlight.search.base import SearchError, SearchResult
from searchlight.search.native import NativeBackend
from searchlight.search.providers import PROVIDER_ENV, ProviderBackend
from searchlight.search.resilience import resilience_history, resilience_metrics
from searchlight.security.sanitizer import sanitize_query
from searchlight.sites_library import (
    enhance_query,
    generate_instructions,
    get_qsl_stats,
    record_domain_read,
)
from searchlight.utils.logger import setup_logging

logger = logging.getLogger("searchlight")

mcp = FastMCP(
    "searchlight",
    instructions=generate_instructions(),
)

# ─── Global State ───────────────────────────────────────────────────────────

_config: SearchlightConfig | None = None
_native: NativeBackend | None = None
_cache: SearchCache | None = None


@dataclass
class SearchStats:
    """In-memory search statistics for observability."""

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


_stats = SearchStats()


def _get_config() -> SearchlightConfig:
    global _config
    if _config is None:
        _config = load_config()
        if _config.verbose:
            setup_logging("DEBUG")
    return _config


def _get_native_backend() -> NativeBackend:
    global _native
    if _native is None:
        _native = NativeBackend(preferred_backend=_get_config().backend)
    return _native


def _get_cache() -> SearchCache:
    global _cache
    if _cache is None:
        cfg = _get_config()
        _cache = SearchCache(
            db_path=cfg.cache_db_path,
            ttl_hours=cfg.cache_ttl_hours,
            max_size_mb=cfg.cache_max_size_mb,
        )
    return _cache


def _extract_content_worker(connection, html: str, url: str) -> None:
    """Execute extraction in an isolated child process."""
    try:
        connection.send((True, extract_content(html, url=url)))
    except Exception as exc:
        connection.send((False, repr(exc)))
    finally:
        connection.close()


async def _extract_content_with_timeout(html: str, url: str, timeout: float):
    """Run CPU-heavy extraction in a killable process with a hard timeout."""
    context = multiprocessing.get_context("spawn")
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_extract_content_worker, args=(sender, html, url))
    process.start()
    sender.close()
    deadline = time.monotonic() + max(1.0, timeout)
    try:
        while time.monotonic() < deadline:
            if receiver.poll():
                ok, value = receiver.recv()
                if ok:
                    return value
                raise RuntimeError(f"content extraction failed: {value}")
            if not process.is_alive():
                raise RuntimeError("content extraction worker exited without a result")
            await asyncio.sleep(0.05)
        raise asyncio.TimeoutError
    finally:
        receiver.close()
        if process.is_alive():
            process.terminate()
        process.join(timeout=2)


# ─── Source Classification (R5) ─────────────────────────────────────────────


def _classify_source(url: str) -> str:
    """Classify a URL by source type."""
    u = url.lower()
    if "github.com" in u:
        return "GitHub"
    if "youtube.com" in u:
        return "Video"
    if "stackoverflow.com" in u:
        return "Q&A"
    if any(d in u for d in ["docs.python.org", "docs.djangoproject.com", "docs.rs"]):
        return "Official"
    if any(d in u for d in ["docs.", "documentation", "readthedocs", "mdn.mozilla.org"]):
        return "Docs"
    if any(d in u for d in ["medium.com", "blog.", "dev.to", "towardsdatascience"]):
        return "Blog"
    return "Web"


def _extract_domain(url: str) -> str:
    try:
        return urlparse(url).netloc.replace("www.", "")
    except Exception:
        return url


# ─── Output Formatting (R6 — Compact Markdown) ──────────────────────────────


def _results_to_markdown(
    query: str,
    results: list[SearchResult],
    elapsed_ms: int,
    backend_name: str,
    cache_status: str = "MISS",
) -> str:
    if not results:
        return f'## No Results: "{query}"\n> via {backend_name} ({elapsed_ms}ms, cache:{cache_status})'

    lines = [
        f'## "{query}" — {len(results)} results via {backend_name} ({elapsed_ms}ms, cache:{cache_status})\n'
    ]

    for r in results:
        type_tag = f" [{r.source_type}]" if r.source_type and r.source_type != "Web" else ""
        date_tag = f" ({r.date})" if r.date else ""
        domain = _extract_domain(r.url)
        lines.append(f"{r.rank}. **{r.title}**{type_tag}{date_tag} — {domain}")
        lines.append(f"   {r.url}")
        lines.append(f"   {r.snippet}\n")

    return "\n".join(lines)


def _results_to_structured(
    query: str,
    results: list[SearchResult],
    elapsed_ms: int,
    backend_name: str,
    *,
    errors: list[str] | None = None,
) -> str:
    """Render a stable JSON envelope for programmatic MCP consumers."""
    payload = {
        "query": query,
        "backend": backend_name,
        "elapsed_ms": elapsed_ms,
        "result_count": len(results),
        "errors": errors or [],
        "results": [
            {
                "rank": result.rank,
                "title": result.title,
                "url": result.url,
                "snippet": result.snippet,
                "source": result.source,
                "source_type": result.source_type or _classify_source(result.url),
                "date": result.date,
            }
            for result in results
        ],
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def _read_to_markdown(data: dict, max_length: int = 10000, cache_status: str = "MISS") -> str:
    """Render cached read data to Markdown."""
    text = data["text"]
    # Use section-aware truncation for markdown content
    if "#" in text or "**" in text or "- " in text:
        truncated_text, _ = truncate_markdown(text, max_length)
    else:
        truncated_text = truncate_content(text, max_length)

    # Quality display
    quality_report = data.get("quality_report")
    if quality_report and isinstance(quality_report, dict):
        from searchlight.reader.extractor import QualityReport
        qr = QualityReport(**quality_report)
        quality_label = str(qr)
    else:
        quality = data.get("quality_score", 0)
        quality_label = f"{quality:.0%}" if quality > 0 else "N/A"

    return (
        f"## {data['title']}\n\n"
        f"> URL: {data['url']} | Method: {data['method']} | Quality: {quality_label} | cache:{cache_status}\n\n"
        f"{truncated_text}"
    )


# ─── Error Formatting (R7 — Smart Suggestions) ──────────────────────────────


def _error_markdown(error: Exception, context: dict) -> str:
    error_type = type(error).__name__
    error_msg = str(error)

    suggestions = []
    fastest = _stats.get_fastest_backend()
    if isinstance(error, SearchError) and error.tried_backends:
        tried = ", ".join(error.tried_backends)
        suggestions.append(f"**Tried**: {tried}")
        suggestions.append("- Try a simpler, shorter query")
        suggestions.append(f"- Try: `search_config(action='set_backend', backend='{fastest}')` to use fastest backend")
        suggestions.append("- Try: `search_config(action='health_check')` to diagnose connectivity")
        suggestions.append("- Wait a moment and retry — rate limiting may be temporary")
    elif isinstance(error, TimeoutError) or "timeout" in error_msg.lower():
        suggestions.append("- The request took too long")
        suggestions.append("- Try `web_search` instead of `web_search_and_read` for faster results")
        suggestions.append("- Try: `search_config(action='set_backend', backend='bing')` to switch backend")
    else:
        suggestions.append("- Try a different query or simplify your search terms")
        suggestions.append("- Try: `search_config(action='health_check')` to diagnose")

    return (
        f"## Error\n\n"
        f"**Type**: {error_type}\n"
        f"**Message**: {error_msg}\n\n"
        f"**Suggestions**:\n"
        + "\n".join(suggestions)
    )


# ─── Search Helper ───────────────────────────────────────────────────────────


async def _search_with_fallback(
    query: str,
    max_results: int = 10,
    language: str | None = None,
    time_range: str | None = None,
    backend_override: str | None = None,
) -> tuple[list[SearchResult], str, int]:
    """Search using NativeBackend with automatic failover across engines."""
    start = time.monotonic()

    native = _get_native_backend()
    if backend_override:
        native = NativeBackend(preferred_backend=backend_override)
    if backend_override:
        results = await native.search(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
        )
    else:
        results = await native.federated_search(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
        )
    elapsed = int((time.monotonic() - start) * 1000)
    return results, native.name, elapsed


# ─── MCP Tools ───────────────────────────────────────────────────────────────


@mcp.tool()
async def web_search(
    query: str,
    max_results: int = 10,
    language: str | None = None,
    time_range: str | None = None,
    backend: str | None = None,
) -> str:
    """Search the web using multiple engines (Bing, Baidu, Yandex, Brave, DuckDuckGo).

    Use for: finding documentation, error solutions, current information, comparisons.
    Returns: Markdown-formatted results with titles, URLs, and snippets.

    Args:
        query: Search terms (max 500 chars). Be specific for better results.
        max_results: Number of results (1-20, default 10).
        language: Language code (zh, en, ja, etc.).
        time_range: Filter by recency: "day", "week", "month", "year".
        backend: Override backend for this search (auto/bing/bing_cn/baidu/yandex/brave/duckduckgo/google_cse/searxng).
    """
    try:
        # Sanitize query
        query, was_truncated = sanitize_query(query)

        # Quality Site Library: enhance query with authoritative keywords
        original_query = query
        query, matched_categories = enhance_query(query)
        if matched_categories:
            logger.info(f"QSL: enhanced query with categories: {matched_categories}")

        # Ensure reachability probe has run (so auto chain is correct even on cache hit)
        native = _get_native_backend()
        if native._reachability_cache is None:
            native._reachability_cache = await native._probe_reachability()
            native._reachability_ts = time.monotonic()

        # Check cache (now returns dict or None)
        cache = _get_cache()
        cache_key = SearchCache._make_key(
            "search",
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            backend=backend or _get_config().backend,
        )
        cached = await cache.get(cache_key, "search", time_range=time_range)
        if cached:
            results = [SearchResult(**r) for r in cached["results"]]
            md = _results_to_markdown(query, results, cached["elapsed_ms"], cached["backend"], cache_status="HIT")
            _stats.record(cached["backend"], cached["elapsed_ms"], cache_hit=True)
            if was_truncated:
                md += "\n\n> Warning: query was truncated to 500 characters"
            return md

        # Search
        results, backend_name, elapsed_ms = await _search_with_fallback(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            backend_override=backend,
        )

        # Classify source types
        for r in results:
            r.source_type = _classify_source(r.url)

        # Post-process through the single shared pipeline
        results = postprocess(
            original_query,
            results,
            limit=max_results,
            matched_categories=matched_categories,
        )

        md = _results_to_markdown(query, results, elapsed_ms, backend_name, cache_status="MISS")
        _stats.record(backend_name, elapsed_ms)

        if was_truncated:
            md += "\n\n> Warning: query was truncated to 500 characters"

        # Cache as structured data (skip empty results)
        if results:
            cache_data = {
                "results": [
                    {
                        "title": r.title,
                        "url": r.url,
                        "snippet": r.snippet,
                        "source": r.source,
                        "rank": r.rank,
                        "date": r.date,
                        "source_type": r.source_type,
                    }
                    for r in results
                ],
                "backend": backend_name,
                "elapsed_ms": elapsed_ms,
            }
            await cache.set(cache_key, cache_data)

        return md
    except SearchError as e:
        _stats.record("error", 0, error=True)
        return _error_markdown(e, {"query": query[:50]})
    except Exception as e:
        _stats.record("error", 0, error=True)
        return _error_markdown(e, {"query": query[:50]})


@mcp.tool()
async def web_search_structured(
    query: str,
    max_results: int = 10,
    language: str | None = None,
    time_range: str | None = None,
    backend: str | None = None,
) -> str:
    """Search and return a stable JSON envelope for downstream agents."""
    clean_query, _ = sanitize_query(query)
    search_query, matched_categories = enhance_query(clean_query)
    max_results = max(1, min(max_results, 20))
    started = time.monotonic()
    try:
        results, backend_name, _ = await _search_with_fallback(
            query=search_query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            backend_override=backend,
        )
        for result in results:
            result.source_type = _classify_source(result.url)
        results = postprocess(
            clean_query,
            results,
            limit=max_results,
            matched_categories=matched_categories,
        )
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return _results_to_structured(clean_query, results, elapsed_ms, backend_name)
    except SearchError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return _results_to_structured(clean_query, [], elapsed_ms, "error", errors=exc.tried_backends)
    except Exception as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        return _results_to_structured(clean_query, [], elapsed_ms, "error", errors=[type(exc).__name__])


@mcp.tool()
async def web_read(url: str, max_length: int = 10000, mode: str = "full") -> str:
    """Read and extract main content from a web page.

    Use for: getting detailed content from a specific URL.
    Returns: Clean Markdown extracted from the page (not raw HTML).

    Extraction uses trafilatura -> readability -> BeautifulSoup fallback chain.
    For token efficiency, prefer mode="preview" first to check page relevance,
    then mode="full" to read specific pages in detail.

    Args:
        url: URL to read.
        max_length: Maximum characters to return (default 10000).
        mode: "preview" (title + headings + first paragraphs) or "full" (complete content).
    """
    if not is_valid_url(url):
        return f'## Error\n\nInvalid URL: "{url}". Please provide a valid HTTP/HTTPS URL.'

    # Check cache
    cache = _get_cache()
    cache_key = SearchCache._make_key(
        "read", url=normalize_cache_url(url), max_length=max_length, mode=mode
    )
    cached = await cache.get(cache_key, "read")
    if cached:
        cached_verdict = detect(cached.get("text", ""), 200, url)
        if cached_verdict.blocked:
            cached = None
    if cached:
        _stats.record("cache", 0, cache_hit=True)
        return _read_to_markdown(cached, max_length, cache_status="HIT")

    try:
        cfg = _get_config()
        page = await fetch_page(
            url,
            timeout=cfg.timeout_seconds,
            proxy=cfg.tor_proxy or None,
            allow_onion=cfg.onion_enabled,
        )
    except AccessBlockedError as e:
        return (
            f"## Access blocked\n\n{e}\n\n"
            "Strict access mode rejected the response before extraction."
        )
    except Exception as e:
        return f"## Error\n\nFailed to fetch {url}: {e}"

    if not page.is_success:
        return f"## Error\n\nHTTP {page.status_code} for {url}"
    if page.blocked and page.access:
        return (
            f"## Access blocked\n\n"
            f"> URL: {url} | access_kind: {page.access.kind.value} | access_tier: T0\n\n"
            f"Access control detected; the page was not passed to the extractor. "
            f"Reason: {page.access_reason or page.access.kind.value}."
        )

    try:
        extracted = await _extract_content_with_timeout(page.html, url, _get_config().timeout_seconds)
    except asyncio.TimeoutError:
        return f"## Error\n\nContent extraction timed out for {url}. Try mode=preview or a smaller source."

    if not extracted.success or not extracted.text:
        if extracted.quality_report and extracted.quality_report.is_js_rendered:
            # Try Jina AI Reader proxy for JS-rendered pages
            try:
                if is_onion_url(url):
                    return f"## Error\n\nCould not extract content from onion URL {url}."
                jina_page = await fetch_via_jina(url)
                if jina_page.is_success and not jina_page.blocked and jina_page.html and len(jina_page.html.strip()) > 50:
                    return (
                        f"## {extracted.title or 'Page Content'}\n\n"
                        f"> URL: {page.url} | Method: jina-proxy | cache:MISS\n\n"
                        f"{jina_page.html[:max_length]}"
                    )
            except Exception as jina_err:
                logger.debug(f"Jina proxy failed for {url}: {jina_err}")
            return f"## Error\n\nCould not extract content from {url}. This is a JavaScript-rendered page. Tried browser proxy without success."
        return f"## Error\n\nCould not extract content from {url}. The page may require JavaScript rendering."

    # Quality Site Library: auto-learn from high-quality reads
    domain = _extract_domain(url)
    if extracted.quality_report and extracted.quality_report.overall > 0:
        try:
            record_domain_read(domain, extracted.quality_report.overall)
        except Exception:
            pass  # auto-learning is non-critical

    if mode == "preview":
        from searchlight.reader.extractor import extract_preview
        preview_text = extract_preview(extracted.text, max_chars=min(max_length, 1500))
        qr = extracted.quality_report
        quality_label = str(qr) if qr else f"{extracted.quality_score:.0%}"
        import re
        sections = re.findall(r'^## ', extracted.text, re.MULTILINE)
        return (
            f"## {extracted.title}\n\n"
            f"> URL: {page.url} | Method: {extracted.method} | Sections: {len(sections)} | Quality: {quality_label}\n\n"
            f"{preview_text}"
        )

    # Cache as structured data
    cache_data = {
        "title": extracted.title,
        "text": extracted.text,
        "method": extracted.method,
        "quality_score": extracted.quality_score,
        "url": page.url,
    }
    if extracted.quality_report:
        cache_data["quality_report"] = {
            "overall": extracted.quality_report.overall,
            "density": extracted.quality_report.density,
            "structure": extracted.quality_report.structure,
            "noise_free": extracted.quality_report.noise_free,
            "complete": extracted.quality_report.complete,
            "html_clean": extracted.quality_report.html_clean,
            "is_js_rendered": extracted.quality_report.is_js_rendered,
        }
    await cache.set(cache_key, cache_data)

    return _read_to_markdown(cache_data, max_length, cache_status="MISS")


@mcp.tool()
async def access_diagnostics(probe: bool = False) -> str:
    """Return sanitized access-tier configuration and observed classifications.

    The default is local-only and performs no network request. ``probe`` is
    accepted for API compatibility but is not used to contact third parties.
    """
    config = build_access_config()
    tiers = [
        {"tier": "T0", "name": "detect", "configured": True, "available": True},
        {"tier": "T1", "name": "authorized_proxy", "configured": bool(config.proxies), "available": bool(config.proxies)},
        {"tier": "T2", "name": "conventional_browser", "configured": config.browser, "available": config.browser},
        {"tier": "T3", "name": "official_api_or_rss", "configured": True, "available": True},
        {"tier": "T4", "name": "authorized_equivalent_source", "configured": False, "available": False},
        {"tier": "T5", "name": "consented_session", "configured": False, "available": False},
        {"tier": "T6", "name": "human_handoff", "configured": True, "available": True},
    ]
    return json.dumps(
        {
            "probe_requested": probe,
            "probe_performed": False,
            "mode": config.mode,
            "tiers": tiers,
            "metrics": access_metrics.snapshot(),
        },
        ensure_ascii=False,
    )


@mcp.tool()
async def search_metrics() -> str:
    """Return sanitized metrics and persist an aggregate resilience snapshot."""
    cfg = _get_config()
    resilience_snapshot = resilience_metrics.snapshot()
    if cfg.metrics_history_enabled:
        await resilience_history.append(
            cfg.metrics_history_path,
            resilience_snapshot,
            max_entries=cfg.metrics_history_max_entries,
        )
    return json.dumps(
        {"access": access_metrics.snapshot(), "resilience": resilience_snapshot},
        ensure_ascii=False,
    )


@mcp.tool()
async def web_answer(
    query: str,
    max_sources: int = 3,
    language: str | None = None,
    time_range: str | None = None,
) -> str:
    """Answer a question with extractive evidence copied from fetched pages.

    Use when a short, verifiable answer is enough. Returns sentences taken
    verbatim from the sources with their URLs; if no passage matches, it says so
    instead of guessing. Does not synthesize or paraphrase.

    Args:
        query: Search question.
        max_sources: Number of pages to search and read (1-5).
        language: Language code passed to search providers.
        time_range: Public recency filter: day, week, month, or year.
    """
    if max_sources < 1 or max_sources > 5:
        return "## Error\n\nmax_sources must be between 1 and 5."
    clean_query, _was_truncated = sanitize_query(query)
    search_query, matched_categories = enhance_query(clean_query)
    try:
        results, _backend_name, _elapsed_ms = await _search_with_fallback(
            query=search_query,
            max_results=max_sources,
            language=language,
            time_range=time_range,
        )
    except SearchError as exc:
        return _error_markdown(exc, {"query": query[:50]})
    except Exception as exc:
        return _error_markdown(exc, {"query": query[:50]})

    results = postprocess(
        clean_query,
        results,
        limit=max_sources,
        matched_categories=matched_categories,
    )
    documents: list[tuple[str, str]] = []
    for result in results:
        try:
            content = await web_read(result.url, max_length=8000, mode="full")
        except Exception as exc:
            logger.debug("web_answer read failed for %s: %s", result.url, exc)
            continue
        if content.startswith(("## Error", "## No Results")):
            continue
        documents.append((result.url, content))

    answer = extractive_answer(clean_query, documents)
    lines = [f'## Answer: "{query}"', ""]
    if answer["answer"]:
        lines.append(answer["answer"])
        lines.append("")
        lines.append("### Evidence")
        for index, citation in enumerate(answer["citations"], start=1):
            lines.append(f'{index}. {citation["url"]} (chars {citation["start"]}–{citation["end"]})')
    else:
        lines.append("_No supporting passage found in the fetched sources._")
    return "\n".join(lines)


@mcp.tool()
async def web_search_and_read(
    query: str,
    max_results: int = 5,
    max_read: int = 2,
    max_length: int = 10000,
    language: str | None = None,
    time_range: str | None = None,
    backend: str | None = None,
) -> str:
    """Search the web AND read the top results in one call.

    Best for: deep research, comparisons, gathering detailed information.
    Returns: Combined content from the top search results.

    Slower than web_search alone (fetches and reads full pages).
    Use web_search for quick lookups, this tool for comprehensive research.

    Args:
        query: Search query string.
        max_results: Maximum search results (default 5).
        max_read: Number of pages to read (default 2, auto-extends on failure).
        max_length: Maximum characters per page (default 10000).
        language: Language code passed to search providers (pt-BR, en, zh, etc.).
        time_range: Filter by recency: "day", "week", "month", "year".
        backend: Override backend for this search.
    """
    max_read = min(max_read, max_results)
    original_query = query
    query, matched_categories = enhance_query(query)

    # Ensure reachability probe has run
    native = _get_native_backend()
    if native._reachability_cache is None:
        native._reachability_cache = await native._probe_reachability()
        native._reachability_ts = time.monotonic()

    # Step 1: Search
    try:
        results, backend_name, search_ms = await _search_with_fallback(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            backend_override=backend,
        )
    except SearchError as e:
        _stats.record("error", 0, error=True)
        return _error_markdown(e, {"query": query[:50]})
    except Exception as e:
        _stats.record("error", 0, error=True)
        return _error_markdown(e, {"query": query[:50]})

    if not results:
        return f'## No Results\n\nNo results found for "{query}".'

    # Classify + shared post-processing using the same quality policy as web_search
    for r in results:
        r.source_type = _classify_source(r.url)
    results = postprocess(
        original_query,
        results,
        limit=max_results,
        matched_categories=matched_categories,
    )

    # Step 2: Read pages — auto-extend on failure (R4)
    semaphore = asyncio.Semaphore(3)

    async def _read_one(url: str) -> tuple[str, str, str, float, str]:
        """Returns (url, content, method, quality, title)."""
        async with semaphore:
            try:
                if not is_valid_url(url):
                    return url, "*Failed: invalid URL*", "none", 0.0, ""
                cfg = _get_config()
                page = await fetch_page(
                    url,
                    timeout=cfg.timeout_seconds,
                    proxy=cfg.tor_proxy or None,
                    allow_onion=cfg.onion_enabled,
                )
                if not page.is_success:
                    return url, f"*Failed: HTTP {page.status_code}*", "none", 0.0, ""
                extracted = await _extract_content_with_timeout(page.html, url, cfg.timeout_seconds)
                if not extracted.success:
                    return url, "*Could not extract content*", extracted.method, 0.0, ""
                content, _ = truncate_markdown(extracted.text, max_length)
                return url, content, extracted.method, extracted.quality_score, extracted.title
            except Exception as e:
                return url, f"*Error: {e}*", "none", 0.0, ""

    successful_reads: list[tuple[str, str, str, float, str]] = []
    failed_urls: list[tuple[str, str]] = []  # (url, error_msg)

    for r in results:
        if len(successful_reads) >= max_read:
            break
        url, content, method, quality, title = await _read_one(r.url)
        if content.startswith("*"):
            failed_urls.append((url, content))
        else:
            successful_reads.append((url, content, method, quality, title))

    # Build output
    lines = [f'## "{original_query}" — {len(results)} results via {backend_name} ({search_ms}ms)\n']

    total_chars = 0
    page_num = 0
    for url, content, method, quality, title in successful_reads:
        page_num += 1
        total_chars += len(content)
        quality_label = f"{quality:.0%}" if quality > 0 else "N/A"
        lines.append(f"### Page {page_num}: {title}")
        lines.append(f"> {url} | {method} | Quality: {quality_label}\n")
        lines.append(f"{content}\n")
        lines.append("---\n")

    # Show failed URLs briefly
    if failed_urls:
        lines.append(f"### Failed URLs ({len(failed_urls)})")
        for url, err in failed_urls:
            lines.append(f"- {url}: {err}")
        lines.append("")

    # List unread results
    read_urls = {r[0] for r in successful_reads} | {r[0] for r in failed_urls}
    unread = [r for r in results if r.url not in read_urls]
    if unread:
        lines.append("### More Results")
        for r in unread:
            type_tag = f" [{r.source_type}]" if r.source_type and r.source_type != "Web" else ""
            lines.append(f"- **{r.title}**{type_tag} — {_extract_domain(r.url)}")
            lines.append(f"  {r.url}")

    if total_chars > 0:
        lines.append(f"\n> Total: {total_chars:,} chars from {len(successful_reads)} pages")

    return "\n".join(lines)


def _research_queries(query: str, max_queries: int) -> list[str]:
    """Create bounded deterministic subqueries for broad research."""
    parts = [part.strip(" ,") for part in re.split(r"\s+(?:and|versus|vs\.?|e)\s+", query, flags=re.IGNORECASE) if part.strip()]
    candidates = [query.strip(), *[f"{part} {query}" for part in parts[1:]]]
    unique: list[str] = []
    for item in candidates:
        if item and item not in unique:
            unique.append(item[:500])
    return unique[: max(1, min(max_queries, 4))]


@mcp.tool()
async def onion_read(url: str, max_length: int = 10000, mode: str = "full") -> str:
    """Read a public `.onion` page through the explicitly configured Tor proxy.

    Onion access is disabled unless SEARCHLIGHT_ONION_ENABLED=true and
    SEARCHLIGHT_TOR_PROXY is configured. This tool never uses the Jina proxy.
    """
    if not is_onion_url(url):
        return "## Error\n\nThis tool only accepts public .onion URLs."
    cfg = _get_config()
    if not cfg.onion_enabled or not cfg.tor_proxy:
        return "## Error\n\nOnion access is disabled. Configure SEARCHLIGHT_ONION_ENABLED and SEARCHLIGHT_TOR_PROXY."
    return await web_read(url=url, max_length=max_length, mode=mode)


@mcp.tool()
async def deep_research(
    query: str,
    max_queries: int = 3,
    max_results: int = 5,
    max_read: int = 2,
    max_length: int = 6000,
) -> str:
    """Run bounded multi-angle research with traceable source sections.

    The tool expands a question into up to four deterministic angles, searches
    and reads each angle, then returns the collected evidence. It does not claim
    a fact is true merely because a source was found; the host agent performs
    the final synthesis using the included URLs and failure notes.
    """
    if not query.strip():
        return "## Error\n\nA non-empty research query is required."
    queries = _research_queries(query, max_queries)
    max_results = max(1, min(max_results, 10))
    max_read = max(1, min(max_read, max_results))
    sections = [f"## Deep Research\n\nQuery: {query}\nAngles: {len(queries)}\n"]
    for index, subquery in enumerate(queries, start=1):
        try:
            evidence = await web_search_and_read(
                query=subquery,
                max_results=max_results,
                max_read=max_read,
                max_length=max_length,
            )
            sections.append(f"### Angle {index}: {subquery}\n\n{evidence}\n")
        except Exception as exc:
            sections.append(f"### Angle {index}: {subquery}\n\n*Failed: {type(exc).__name__}*\n")
    sections.append("> Research output contains collected evidence, not an independently verified conclusion.")
    return "\n".join(sections)


@mcp.tool()
async def onion_search(query: str, max_results: int = 10, language: str | None = None) -> str:
    """Search public onion indexes through an operator-configured SearXNG instance.

    This requires the existing Tor/onion opt-in and never searches private
    services or bypasses access controls.
    """
    cfg = _get_config()
    if not cfg.onion_enabled or not cfg.tor_proxy:
        return "## Error\n\nOnion search is disabled. Configure SEARCHLIGHT_ONION_ENABLED, SEARCHLIGHT_TOR_PROXY, and SEARXNG_URL."
    if not os.getenv("SEARXNG_URL"):
        return "## Error\n\nOnion search requires an operator-configured SEARXNG_URL with public onion indexes enabled."
    query, _ = sanitize_query(query)
    if not query:
        return "## Error\n\nA non-empty onion search query is required."
    max_results = max(1, min(max_results, 20))
    native = NativeBackend(preferred_backend="searxng")
    try:
        results = await native.search_onion(query, max_results=max_results, language=language)
    except Exception as exc:
        return f"## Onion Search Error\n\n{type(exc).__name__}: public SearXNG onion index unavailable."
    return _results_to_markdown(query, results, 0, "native:searxng:onions")


@mcp.tool()
async def licensed_provider_status() -> str:
    """Report licensed-provider readiness without exposing keys or endpoints."""
    allowlist = {
        item.strip().lower()
        for item in os.getenv("SEARCHLIGHT_LICENSED_PROVIDERS", "").split(",")
        if item.strip()
    }
    providers = [
        {
            "provider": provider,
            "configured": ProviderBackend.configured(provider),
            "enabled_for_auto": provider in allowlist and ProviderBackend.configured(provider),
            "credential_variable": credential_variable,
        }
        for provider, credential_variable in sorted(PROVIDER_ENV.items())
    ]
    return json.dumps(
        {"allowlist": sorted(allowlist), "providers": providers},
        ensure_ascii=False,
        sort_keys=True,
    )


@mcp.tool()
async def search_config(action: str, backend: str | None = None) -> str:
    """View and manage search configuration, cache, and backend status.

    Args:
        action: Action to perform:
            - status: Show current configuration, cache, and statistics
            - health_check: Test backend connectivity
            - clear_cache: Clear all cached search results
            - set_backend: Change default backend (requires 'backend' param)
        backend: Backend name for set_backend (auto/bing/duckduckgo/brave/google/yandex/yahoo).
    """
    cfg = _get_config()

    if action == "status":
        native = _get_native_backend()
        cache = _get_cache()
        cache_stats = await cache.stats()
        backend_usage = ", ".join(f"{k}({v})" for k, v in sorted(_stats.backend_usage.items()))
        # Show reachability status
        reachability = native._reachability_cache
        if reachability is None:
            engine_status = ", ".join(f"{e}(unchecked)" for e in native._engine_endpoints())
        else:
            engine_status = ", ".join(
                f"{e}({'ok' if reachability.get(e, False) else 'unreachable'})"
                for e in native._engine_endpoints()
            )
        qsl_stats = get_qsl_stats()
        return (
            f"## Searchlight v4.0\n\n"
            f"- **Native Backend**: {native._preferred}\n"
            f"- **Federated auto mode**: enabled\n"
            f"- **Onion access**: {'enabled' if cfg.onion_enabled else 'disabled'}\n"
            f"- **Engine status**: {engine_status}\n"
            f"- **Max content**: {cfg.max_content_length:,} chars\n\n"
            f"### Cache\n"
            f"- Entries: {cache_stats['entries']}\n"
            f"- Size: {cache_stats['total_size_mb']} MB\n"
            f"- TTL: {cfg.cache_ttl_hours}h\n\n"
            f"### Quality Site Library\n"
            f"- Categories: {qsl_stats['categories']} | Sites: {qsl_stats['total_sites']} | Auto-learned: {qsl_stats['auto_added']}\n"
            f"- Tracked domains: {qsl_stats['tracked_domains']}\n\n"
            f"### Statistics\n"
            f"- Searches: {_stats.total_searches} | Cache hits: {_stats.cache_hits} ({_stats.cache_hit_rate}) | Errors: {_stats.errors}\n"
            f"- Avg latency: {_stats.avg_latency_ms:.0f}ms\n"
            f"- Backend usage: {backend_usage}\n"
            f"- SSL fallbacks: {_stats.ssl_fallbacks}"
        )

    elif action == "set_backend":
        if not backend:
            return "## Error\n\nBackend name required."
        global _native
        if backend in NativeBackend.AVAILABLE_BACKENDS:
            _native = NativeBackend(preferred_backend=backend)
        else:
            return f"## Error\n\nUnknown backend: {backend}. Available: {NativeBackend.AVAILABLE_BACKENDS}"
        cfg.backend = backend
        return f"## Backend Changed\n\nDefault backend set to **{cfg.backend}**."

    elif action == "clear_cache":
        cache = _get_cache()
        count = await cache.clear()
        return f"## Cache Cleared\n\nRemoved {count} cached entries."

    elif action == "health_check":
        native = _get_native_backend()
        health = await native.health_check()
        rows = "\n".join(f"| {k} | {v} |" for k, v in health.items())
        return f"## Backend Health Check\n\n| Engine | Status |\n|--------|--------|\n{rows}"

    else:
        return (
            f"## Error\n\nUnknown action '{action}'.\n"
            f"Available: status, health_check, clear_cache, set_backend"
        )
