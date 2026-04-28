"""DuckDuckGo search backend — zero configuration, default backend."""

from __future__ import annotations

import asyncio
import logging
from typing import Optional

from duckduckgo_search import DDGS

from searchlight.search.base import SearchBackend, SearchResult

logger = logging.getLogger("searchlight.search.duckduckgo")


class DuckDuckGoBackend(SearchBackend):
    name = "duckduckgo"

    def __init__(self):
        self._ddgs = DDGS()

    async def search(
        self,
        query: str,
        max_results: int = 10,
        language: Optional[str] = None,
        time_range: Optional[str] = None,
        include_domains: Optional[list[str]] = None,
        exclude_domains: Optional[list[str]] = None,
    ) -> list[SearchResult]:
        # Build DDG-compatible region from language
        region = None
        if language:
            region = f"{language}-{language}"

        # Map time_range to DDG format
        timelimit = None
        if time_range:
            mapping = {"day": "d", "week": "w", "month": "m", "year": "y"}
            timelimit = mapping.get(time_range)

        # Run in thread pool since DDGS is synchronous
        loop = asyncio.get_event_loop()
        raw_results = await loop.run_in_executor(
            None,
            lambda: list(self._ddgs.text(
                query,
                region=region,
                timelimit=timelimit,
                max_results=max_results,
            )),
        )

        results = []
        for i, r in enumerate(raw_results):
            url = r.get("href", "")
            domain = self._extract_domain(url)

            # Apply domain filters
            if include_domains and domain not in include_domains:
                continue
            if exclude_domains and domain in exclude_domains:
                continue

            results.append(SearchResult(
                title=r.get("title", ""),
                url=url,
                snippet=r.get("body", ""),
                source=self.name,
                rank=i + 1,
            ))

        return results

    async def is_available(self) -> bool:
        try:
            loop = asyncio.get_event_loop()
            results = await loop.run_in_executor(
                None,
                lambda: list(self._ddgs.text("test", max_results=1)),
            )
            return True
        except Exception as e:
            logger.warning(f"DuckDuckGo health check failed: {e}")
            return False

    async def health_check(self) -> dict:
        try:
            import time
            start = time.monotonic()
            await self.is_available()
            latency = round((time.monotonic() - start) * 1000)
            return {"name": self.name, "available": True, "latency_ms": latency}
        except Exception as e:
            return {"name": self.name, "available": False, "error": str(e)}

    @staticmethod
    def _extract_domain(url: str) -> str:
        try:
            from urllib.parse import urlparse
            return urlparse(url).netloc
        except Exception:
            return ""
