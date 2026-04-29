"""Unified search backend using ddgs v9 with multi-backend support and failover."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Optional

from searchlight.search.base import SearchBackend, SearchError, SearchResult

logger = logging.getLogger("searchlight.search.ddgs")


class DDGSBackend(SearchBackend):
    """Unified search backend powered by ddgs v9.

    Supports 7 backends: auto, bing, duckduckgo, brave, google, yandex, yahoo.
    Automatic failover when primary backend fails.
    """

    AVAILABLE_BACKENDS = ["auto", "bing", "duckduckgo", "brave", "google", "yandex", "yahoo"]
    FAILOVER_CHAIN = ["yandex", "bing", "duckduckgo", "auto"]
    SINGLE_BACKEND_TIMEOUT = 10  # seconds per backend (reduced from 15, ddgs is now fallback)
    MAX_FAILOVER_ATTEMPTS = 2    # max backends to try (reduced from 3)
    TOTAL_TIMEOUT = 15           # overall timeout (reduced from 30)

    def __init__(self, preferred_backend: str = "auto"):
        if preferred_backend not in self.AVAILABLE_BACKENDS:
            raise ValueError(
                f"Unknown backend: {preferred_backend}. Available: {', '.join(self.AVAILABLE_BACKENDS)}"
            )
        self.preferred_backend = preferred_backend
        self._current_backend = preferred_backend

    @property
    def name(self) -> str:
        return f"ddgs:{self._current_backend}"

    def _sync_search(self, query: str, max_results: int, backend: str, region: str) -> list[dict]:
        """Synchronous search — runs in thread via asyncio.to_thread."""
        from ddgs import DDGS

        with DDGS() as ddgs:
            return ddgs.text(query, region=region, max_results=max_results, backend=backend)

    async def search(
        self,
        query: str,
        max_results: int = 10,
        **kwargs,
    ) -> list[SearchResult]:
        """Search with automatic failover across backends.

        Max 3 backends tried, 4s per backend, 12s total.
        """
        region = kwargs.get("region", "us-en")
        backends_to_try = self._build_failover_chain()[: self.MAX_FAILOVER_ATTEMPTS]
        tried: list[str] = []
        start = time.monotonic()

        for backend in backends_to_try:
            elapsed = time.monotonic() - start
            if elapsed > self.TOTAL_TIMEOUT:
                break

            try:
                self._current_backend = backend
                raw_results = await asyncio.wait_for(
                    asyncio.to_thread(self._sync_search, query, max_results, backend, region),
                    timeout=self.SINGLE_BACKEND_TIMEOUT,
                )
                if raw_results:
                    return [
                        SearchResult(
                            title=r.get("title", ""),
                            url=r.get("href", ""),
                            snippet=r.get("body", ""),
                            source=f"ddgs:{backend}",
                            rank=i + 1,
                            date=r.get("date"),
                        )
                        for i, r in enumerate(raw_results)
                    ]
                # No results is valid — don't failover
                return []
            except asyncio.TimeoutError:
                tried.append(f"{backend} (timeout)")
                logger.warning(f"Backend {backend} timed out for query: {query[:50]}")
            except Exception as e:
                tried.append(f"{backend} ({type(e).__name__})")
                logger.warning(f"Backend {backend} failed: {e}")

        raise SearchError(
            f"All {len(tried)} backends failed for query: {query[:50]}",
            tried_backends=tried,
        )

    def _build_failover_chain(self) -> list[str]:
        """Build failover order: preferred backend first, then FAILOVER_CHAIN remainder."""
        chain = [self.preferred_backend]
        for b in self.FAILOVER_CHAIN:
            if b != self.preferred_backend and b not in chain:
                chain.append(b)
        return chain

    async def is_available(self) -> bool:
        try:
            from ddgs import DDGS  # noqa: F401

            return True
        except ImportError:
            return False

    async def health_check(self) -> dict:
        """Lightweight connectivity test — HEAD request to search engines."""
        import httpx

        targets = {
            "duckduckgo": "https://html.duckduckgo.com",
            "bing": "https://www.bing.com",
            "google": "https://www.google.com",
        }
        results = {}
        async with httpx.AsyncClient(timeout=5, follow_redirects=True) as client:
            for name, url in targets.items():
                try:
                    resp = await client.head(url)
                    results[name] = "ok" if resp.status_code < 500 else f"error: HTTP {resp.status_code}"
                except Exception as e:
                    results[name] = f"error: {type(e).__name__}"
        return results
