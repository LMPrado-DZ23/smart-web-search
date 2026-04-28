"""Brave Search API backend."""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from searchlight.search.base import SearchBackend, SearchResult

logger = logging.getLogger("searchlight.search.brave")

BRAVE_SEARCH_URL = "https://api.search.brave.com/res/v1/web/search"


class BraveBackend(SearchBackend):
    name = "brave"

    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(
        self,
        query: str,
        max_results: int = 10,
        language: Optional[str] = None,
        time_range: Optional[str] = None,
        include_domains: Optional[list[str]] = None,
        exclude_domains: Optional[list[str]] = None,
    ) -> list[SearchResult]:
        headers = {
            "Accept": "application/json",
            "Accept-Encoding": "gzip",
            "X-Subscription-Token": self.api_key,
        }

        params = {
            "q": query,
            "count": max_results,
        }

        if language:
            params["search_lang"] = language
        if time_range:
            mapping = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}
            params["freshness"] = mapping.get(time_range, "")

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(BRAVE_SEARCH_URL, headers=headers, params=params)
            response.raise_for_status()
            data = response.json()

        results = []
        web_results = data.get("web", {}).get("results", [])
        for i, item in enumerate(web_results[:max_results]):
            url = item.get("url", "")
            domain = self._extract_domain(url)

            if include_domains and domain not in include_domains:
                continue
            if exclude_domains and domain in exclude_domains:
                continue

            results.append(SearchResult(
                title=item.get("title", ""),
                url=url,
                snippet=item.get("description", ""),
                source=self.name,
                rank=i + 1,
            ))

        return results

    async def is_available(self) -> bool:
        if not self.api_key:
            return False
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(
                    BRAVE_SEARCH_URL,
                    headers={"X-Subscription-Token": self.api_key},
                    params={"q": "test", "count": 1},
                )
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
