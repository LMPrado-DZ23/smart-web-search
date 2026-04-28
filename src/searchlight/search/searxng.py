"""SearXNG backend — self-hosted or community instance."""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from searchlight.search.base import SearchBackend, SearchResult

logger = logging.getLogger("searchlight.search.searxng")


class SearXNGBackend(SearchBackend):
    name = "searxng"

    def __init__(self, url: str):
        self.url = url.rstrip("/")

    async def search(
        self,
        query: str,
        max_results: int = 10,
        language: Optional[str] = None,
        time_range: Optional[str] = None,
        include_domains: Optional[list[str]] = None,
        exclude_domains: Optional[list[str]] = None,
    ) -> list[SearchResult]:
        params = {
            "q": query,
            "format": "json",
            "pageno": 1,
        }

        if language:
            params["language"] = language
        if time_range:
            params["time_range"] = time_range

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(f"{self.url}/search", params=params)
            response.raise_for_status()
            data = response.json()

        results = []
        for i, item in enumerate(data.get("results", [])[:max_results]):
            url = item.get("url", "")
            domain = self._extract_domain(url)

            if include_domains and domain not in include_domains:
                continue
            if exclude_domains and domain in exclude_domains:
                continue

            results.append(SearchResult(
                title=item.get("title", ""),
                url=url,
                snippet=item.get("content", ""),
                source=self.name,
                rank=i + 1,
            ))

        return results

    async def is_available(self) -> bool:
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(f"{self.url}/search", params={"q": "test", "format": "json"})
                return r.status_code == 200
        except Exception:
            return False

    async def health_check(self) -> dict:
        import time as _time
        start = _time.monotonic()
        available = await self.is_available()
        latency = round((_time.monotonic() - start) * 1000)
        return {"name": self.name, "available": available, "latency_ms": latency}

    @staticmethod
    def _extract_domain(url: str) -> str:
        from urllib.parse import urlparse
        try:
            return urlparse(url).netloc
        except Exception:
            return ""
