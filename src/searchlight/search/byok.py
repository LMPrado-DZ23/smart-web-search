"""BYOK backend — Google Custom Search (bring your own key)."""

from __future__ import annotations

import logging
from typing import Optional

import httpx

from searchlight.search.base import SearchBackend, SearchResult

logger = logging.getLogger("searchlight.search.byok")

GOOGLE_SEARCH_URL = "https://www.googleapis.com/customsearch/v1"


class GoogleBYOKBackend(SearchBackend):
    name = "byok"

    def __init__(self, api_key: str, cx: str = ""):
        self.api_key = api_key
        self.cx = cx

    async def search(
        self,
        query: str,
        max_results: int = 10,
        language: Optional[str] = None,
        time_range: Optional[str] = None,
        include_domains: Optional[list[str]] = None,
        exclude_domains: Optional[list[str]] = None,
    ) -> list[SearchResult]:
        if not self.api_key or not self.cx:
            raise ValueError("Google Custom Search requires both API key and CX (custom search engine ID)")

        params = {
            "key": self.api_key,
            "cx": self.cx,
            "q": query,
            "num": min(max_results, 10),
        }

        if language:
            params["lr"] = f"lang_{language}"
        if time_range:
            mapping = {"day": "d1", "week": "w1", "month": "m1", "year": "y1"}
            params["dateRestrict"] = mapping.get(time_range, "")

        # Add site search filters
        if include_domains:
            params["siteSearch"] = " OR ".join(include_domains)
            params["siteSearchFilter"] = "i"
        if exclude_domains:
            params["siteSearch"] = " OR ".join(exclude_domains)
            params["siteSearchFilter"] = "e"

        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(GOOGLE_SEARCH_URL, params=params)
            response.raise_for_status()
            data = response.json()

        results = []
        for i, item in enumerate(data.get("items", [])):
            results.append(SearchResult(
                title=item.get("title", ""),
                url=item.get("link", ""),
                snippet=item.get("snippet", ""),
                source=self.name,
                rank=i + 1,
            ))

        return results

    async def is_available(self) -> bool:
        if not self.api_key or not self.cx:
            return False
        try:
            async with httpx.AsyncClient(timeout=5) as client:
                r = await client.get(GOOGLE_SEARCH_URL, params={
                    "key": self.api_key,
                    "cx": self.cx,
                    "q": "test",
                    "num": 1,
                })
                return r.status_code == 200
        except Exception:
            return False

    async def health_check(self) -> dict:
        import time as _time
        start = _time.monotonic()
        available = await self.is_available()
        latency = round((_time.monotonic() - start) * 1000)
        return {"name": self.name, "available": available, "latency_ms": latency}
