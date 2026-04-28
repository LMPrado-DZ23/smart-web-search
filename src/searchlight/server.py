"""FastMCP Server for Searchlight — web search MCP tools."""

from __future__ import annotations

import logging
import time
from typing import Optional

from fastmcp import FastMCP

from searchlight.cache.sqlite import SearchCache
from searchlight.config import load_config, SearchlightConfig
from searchlight.processing.filter import filter_results
from searchlight.processing.truncator import truncate_content
from searchlight.reader.fetcher import fetch_page, is_valid_url
from searchlight.reader.extractor import extract_content
from searchlight.search.base import SearchBackend, SearchResult
from searchlight.search.brave import BraveBackend
from searchlight.search.byok import GoogleBYOKBackend
from searchlight.search.duckduckgo import DuckDuckGoBackend
from searchlight.search.searxng import SearXNGBackend
from searchlight.security.sanitizer import sanitize_query, detect_secrets
from searchlight.utils.health import check_all_backends
from searchlight.utils.logger import setup_logging

logger = logging.getLogger("searchlight")

mcp = FastMCP("searchlight", instructions="Free web search for AI coding tools. Use web_search to find information, web_read to read page content.")

# Global state
_config: Optional[SearchlightConfig] = None
_backends: list[SearchBackend] = []
_cache: Optional[SearchCache] = None


def _get_config() -> SearchlightConfig:
    global _config
    if _config is None:
        _config = load_config()
    return _config


def _get_cache() -> SearchCache:
    global _cache
    if _cache is None:
        cfg = _get_config()
        _cache = SearchCache(
            db_path=cfg.cache.db_path,
            ttl_hours=cfg.cache.ttl_hours,
            max_size_mb=cfg.cache.max_size_mb,
        )
    return _cache


def _get_backends() -> list[SearchBackend]:
    global _backends
    if not _backends:
        cfg = _get_config()
        for bc in cfg.backends:
            if not bc.enabled:
                continue
            if bc.name == "duckduckgo":
                _backends.append(DuckDuckGoBackend())
            elif bc.name == "brave" and bc.api_key:
                _backends.append(BraveBackend(bc.api_key))
            elif bc.name == "searxng" and bc.url:
                _backends.append(SearXNGBackend(bc.url))
            elif bc.name == "byok" and bc.api_key:
                _backends.append(GoogleBYOKBackend(
                    api_key=bc.api_key,
                    cx=getattr(bc, "provider_extra", ""),
                ))
        # Ensure at least DDG is available
        if not _backends:
            _backends.append(DuckDuckGoBackend())
        # Sort by priority
        _backends.sort(key=lambda b: next(
            (bc.priority for bc in cfg.backends if bc.name == b.name), 99
        ))
    return _backends


def _results_to_markdown(query: str, results: list[SearchResult], elapsed_ms: int, backend_name: str) -> str:
    if not results:
        return f"## No Results\n\nNo results found for \"{query}\".\n\n*Search completed in {elapsed_ms}ms via {backend_name}*"

    lines = [f"## Search Results for \"{query}\"\n"]
    for r in results:
        lines.append(f"{r.rank}. **{r.title}**\n   {r.url}\n   {r.snippet}\n")
    lines.append(f"---\n*Found {len(results)} results in {elapsed_ms}ms via {backend_name}*")
    return "\n".join(lines)


def _error_markdown(query: str, tried: list[str], error: str) -> str:
    return (
        f"## Search Failed\n\n"
        f"All search backends failed for query \"{query}\".\n"
        f"Backends tried: {', '.join(tried)}.\n"
        f"Last error: {error}\n\n"
        f"**Suggestions:** Try again later, configure an API key via environment variables, or check your network."
    )


async def _search_with_fallback(
    query: str,
    max_results: int = 10,
    language: Optional[str] = None,
    time_range: Optional[str] = None,
    include_domains: Optional[list[str]] = None,
    exclude_domains: Optional[list[str]] = None,
) -> tuple[list[SearchResult], str, int]:
    """Try backends in priority order with fallback. Returns (results, backend_name, elapsed_ms)."""
    backends = _get_backends()
    tried = []
    last_error = ""

    for backend in backends:
        try:
            start = time.monotonic()
            results = await backend.search(
                query=query,
                max_results=max_results,
                language=language,
                time_range=time_range,
                include_domains=include_domains,
                exclude_domains=exclude_domains,
            )
            elapsed = int((time.monotonic() - start) * 1000)
            if results:
                return results, backend.name, elapsed
            # Empty results is valid — no fallback needed
            return [], backend.name, elapsed
        except Exception as e:
            tried.append(f"{backend.name} ({str(e)[:50]})")
            last_error = str(e)
            logger.warning(f"Backend {backend.name} failed: {e}")
            continue

    # All backends failed
    elapsed = int((time.monotonic() - start) * 1000) if 'start' in dir() else 0
    raise RuntimeError(_error_markdown(query, tried, last_error))


@mcp.tool()
async def web_search(
    query: str,
    max_results: int = 10,
    language: Optional[str] = None,
    time_range: Optional[str] = None,
    include_domains: Optional[list[str]] = None,
    exclude_domains: Optional[list[str]] = None,
) -> str:
    """Search the web and return results as Markdown.

    Args:
        query: Search query string
        max_results: Maximum number of results (default 10)
        language: Filter by language code (zh, en, ja, etc.)
        time_range: Filter by time (day, week, month, year)
        include_domains: Only include results from these domains
        exclude_domains: Exclude results from these domains
    """
    try:
        # Sanitize query
        cfg = _get_config()
        if cfg.security.sanitize_queries:
            secrets = detect_secrets(query)
            if secrets:
                logger.warning(f"Detected potential secrets in query: {secrets}")
            query = sanitize_query(query)

        # Check cache first
        if cfg.cache.enabled:
            cache = _get_cache()
            cache_key = SearchCache._make_key(
                "search",
                query=query,
                max_results=max_results,
                language=language,
                time_range=time_range,
                include_domains=include_domains,
                exclude_domains=exclude_domains,
            )
            cached = await cache.get(cache_key)
            if cached:
                return cached

        results, backend_name, elapsed_ms = await _search_with_fallback(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            include_domains=include_domains,
            exclude_domains=exclude_domains,
        )
        md = _results_to_markdown(query, results, elapsed_ms, backend_name)

        # Filter spam if enabled
        if cfg.processing.filter_spam:
            filtered = filter_results(results, cfg.security.blocked_domains)
            md = _results_to_markdown(query, filtered, elapsed_ms, backend_name)

        # Store in cache
        if cfg.cache.enabled:
            await cache.set(cache_key, md)

        return md
    except RuntimeError as e:
        return str(e)
    except Exception as e:
        return _error_markdown(query, [], str(e))


@mcp.tool()
async def web_read(
    url: str,
    max_length: int = 10000,
    output_format: str = "markdown",
) -> str:
    """Read and extract content from a web page.

    Args:
        url: URL to read
        max_length: Maximum characters to return (default 10000)
        output_format: Output format - "markdown" or "text" (default: markdown)
    """
    if not is_valid_url(url):
        return f'## Error\n\nInvalid URL: "{url}". Please provide a valid HTTP/HTTPS URL.'

    try:
        page = await fetch_page(url)
    except Exception as e:
        return f"## Error\n\nFailed to fetch {url}: {e}"

    if not page.is_success:
        return f"## Error\n\nHTTP {page.status_code} for {url}"

    extracted = extract_content(page.html, url=url)

    if not extracted.success or not extracted.text:
        return f"## Error\n\nCould not extract content from {url}. The page may require JavaScript rendering."

    content = extracted.text[:max_length]
    if len(extracted.text) > max_length:
        content += f"\n\n...[truncated, {len(extracted.text)} total characters]"

    if output_format == "text":
        return content

    # Markdown format
    return f"# {extracted.title}\n\nSource: {page.url}\n\n{content}"


@mcp.tool()
async def web_search_and_read(
    query: str,
    max_results: int = 5,
    max_read: int = 2,
    language: Optional[str] = None,
    time_range: Optional[str] = None,
    include_domains: Optional[list[str]] = None,
    exclude_domains: Optional[list[str]] = None,
) -> str:
    """Search the web and read top results content in one call.

    Args:
        query: Search query string
        max_results: Maximum search results (default 5)
        max_read: Number of results to read in parallel (default 2)
        language: Filter by language code
        time_range: Filter by time (day, week, month, year)
        include_domains: Only include results from these domains
        exclude_domains: Exclude results from these domains
    """
    import asyncio

    # Step 1: Search
    try:
        results, backend_name, search_ms = await _search_with_fallback(
            query=query,
            max_results=max_results,
            language=language,
            time_range=time_range,
            include_domains=include_domains,
            exclude_domains=exclude_domains,
        )
    except RuntimeError as e:
        return str(e)
    except Exception as e:
        return _error_markdown(query, [], str(e))

    if not results:
        return f"## No Results\n\nNo results found for \"{query}\"."

    # Step 2: Read top N results in parallel
    urls_to_read = [r.url for r in results[:max_read]]

    async def _read_one(url: str) -> tuple[str, str]:
        try:
            if not is_valid_url(url):
                return url, f"*Failed: invalid URL*"
            page = await fetch_page(url)
            if not page.is_success:
                return url, f"*Failed: HTTP {page.status_code}*"
            extracted = extract_content(page.html, url=url)
            if not extracted.success:
                return url, f"*Could not extract content*"
            cfg = _get_config()
            content = extracted.text[:cfg.processing.max_content_length]
            return url, f"### {extracted.title}\nSource: {page.url}\n\n{content}"
        except Exception as e:
            return url, f"*Error: {e}*"

    read_tasks = [_read_one(url) for url in urls_to_read]
    read_results = await asyncio.gather(*read_tasks)

    # Build output
    lines = [f"## Search & Read: \"{query}\"\n"]
    lines.append(f"*Found {len(results)} results via {backend_name} in {search_ms}ms*\n")

    for url, content in read_results:
        lines.append(content)
        lines.append("")

    # List unread results
    if len(results) > max_read:
        lines.append("---\n### More Results")
        for r in results[max_read:]:
            lines.append(f"- **{r.title}**\n  {r.url}\n  {r.snippet}")

    return "\n".join(lines)


@mcp.tool()
async def search_config(action: str, backend: Optional[str] = None) -> str:
    """View and manage search configuration, cache, and backend status.

    Args:
        action: Action to perform:
            - status: Show current configuration and active backends
            - set_backend: Change default backend (requires 'backend' param)
            - clear_cache: Clear all cached search results
            - health_check: Test all backends and report availability
            - quota: Show API usage quota for each backend
        backend: Backend name for set_backend action (duckduckgo, brave, searxng, byok)
    """
    cfg = _get_config()
    backends = _get_backends()

    if action == "status":
        backends_info = []
        for bc in cfg.backends:
            status = "enabled" if bc.enabled else "disabled"
            has_key = " (has key)" if bc.api_key else ""
            backends_info.append(f"- **{bc.name}** — {status}, priority {bc.priority}{has_key}")

        cache_info = ""
        if cfg.cache.enabled:
            try:
                cache = _get_cache()
                stats = await cache.stats()
                cache_info = (
                    f"### Cache\n"
                    f"- Entries: {stats['entries']}\n"
                    f"- Size: {stats['total_size_mb']} MB\n"
                    f"- Total accesses: {stats['total_accesses']}\n"
                )
            except Exception:
                cache_info = "### Cache\n- Not initialized\n"

        return (
            f"## Searchlight Status\n\n"
            f"- Version: 0.1.0\n"
            f"- Default backend: {cfg.default_backend}\n"
            f"- Verbose: {cfg.verbose}\n\n"
            f"### Backends\n"
            + "\n".join(backends_info)
            + f"\n\n{cache_info}"
        )

    elif action == "set_backend":
        if not backend:
            return "## Error\n\nThe 'backend' parameter is required for set_backend action.\nAvailable: duckduckgo, brave, searxng, byok"
        valid = ["duckduckgo", "brave", "searxng", "byok"]
        if backend not in valid:
            return f"## Error\n\nUnknown backend '{backend}'. Available: {', '.join(valid)}"
        # Note: this only changes the runtime preference, not the config file
        # Move the selected backend to highest priority
        global _backends
        target = None
        for b in backends:
            if b.name == backend:
                target = b
                break
        if target:
            _backends = [target] + [b for b in backends if b.name != backend]
            return f"## Backend Changed\n\nDefault backend set to **{backend}**."
        return f"## Error\n\nBackend '{backend}' is not available. It may require configuration (API key, URL, etc.)."

    elif action == "clear_cache":
        if not cfg.cache.enabled:
            return "## Cache Disabled\n\nCaching is not enabled."
        cache = _get_cache()
        count = await cache.clear()
        return f"## Cache Cleared\n\nRemoved {count} cached entries."

    elif action == "health_check":
        results = await check_all_backends(backends)
        lines = ["## Backend Health Check\n"]
        for r in results:
            status = "OK" if r.get("available") else "DOWN"
            latency = r.get("latency_ms", "?")
            error = r.get("error", "")
            line = f"- **{r['name']}**: {status} ({latency}ms)"
            if error:
                line += f" — {error}"
            lines.append(line)
        return "\n".join(lines)

    elif action == "quota":
        lines = ["## API Quota\n"]
        for bc in cfg.backends:
            if bc.name == "duckduckgo":
                lines.append(f"- **DuckDuckGo**: Unlimited (scraping-based, may hit rate limits)")
            elif bc.name == "brave":
                has_key = "Yes" if bc.api_key else "No"
                lines.append(f"- **Brave Search**: 2,000/month free tier | API Key: {has_key}")
            elif bc.name == "searxng":
                url = bc.url or "Not configured"
                lines.append(f"- **SearXNG**: Unlimited | URL: {url}")
            elif bc.name == "byok":
                has_key = "Yes" if bc.api_key else "No"
                lines.append(f"- **Google BYOK**: 100/day free tier | API Key: {has_key}")
        return "\n".join(lines)

    else:
        return f"## Error\n\nUnknown action '{action}'. Available: status, set_backend, clear_cache, health_check, quota"
