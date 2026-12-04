"""Licensed search-provider adapters used by the optional runtime federation.

Secrets are read only from the process environment and are never included in
errors, metrics, or returned result metadata.  The adapters intentionally keep
their response contract small so provider failures remain isolated from native
and self-hosted engines.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

PROVIDER_ENV = {
    "tavily": "TAVILY_API_KEY",
    "exa": "EXA_API_KEY",
    "serper": "SERPER_API_KEY",
    "serpapi": "SERPAPI_API_KEY",
    "brave_api": "BRAVE_SEARCH_API_KEY",
    "jina": "JINA_API_KEY",
    "linkup": "LINKUP_API_KEY",
    "kagi": "KAGI_API_KEY",
    "firecrawl": "FIRECRAWL_API_KEY",
    "perplexity": "PERPLEXITY_API_KEY",
    "parallel": "PARALLEL_API_KEY",
    "langsearch": "LANGSEARCH_API_KEY",
    "tinyfish": "TINYFISH_API_KEY",
    "keenable": "KEENABLE_API_KEY",
    "open-websearch": "OPEN_WEBSEARCH_API_KEY",
    "agent-search": "AGENT_SEARCH_API_KEY",
    "jiro": "JIRO_SEARCH_API_KEY",
}

PROVIDER_ENDPOINT_ENV = {
    "langsearch": "LANGSEARCH_SEARCH_ENDPOINT",
    "tinyfish": "TINYFISH_SEARCH_ENDPOINT",
    "keenable": "KEENABLE_SEARCH_ENDPOINT",
    "open-websearch": "OPEN_WEBSEARCH_ENDPOINT",
    "agent-search": "AGENT_SEARCH_ENDPOINT",
    "jiro": "JIRO_SEARCH_ENDPOINT",
}


class ProviderBackend:
    """Small async adapter set for official licensed search APIs."""

    def __init__(self, client: httpx.AsyncClient | None = None):
        self._client = client

    @staticmethod
    def configured(provider: str) -> bool:
        key = PROVIDER_ENV.get(provider)
        endpoint_key = PROVIDER_ENDPOINT_ENV.get(provider)
        return bool(key and os.getenv(key) and (not endpoint_key or os.getenv(endpoint_key)))

    async def search(
        self,
        provider: str,
        query: str,
        max_results: int,
        *,
        language: str | None = None,
        time_range: str | None = None,
    ) -> list[dict[str, Any]]:
        if provider not in PROVIDER_ENV:
            raise ValueError(f"Unknown licensed provider: {provider}")
        if not self.configured(provider):
            raise RuntimeError(f"{PROVIDER_ENV[provider]} is not configured")
        if provider == "tavily":
            return await self._tavily(query, max_results, language, time_range)
        if provider == "exa":
            return await self._exa(query, max_results)
        if provider == "serper":
            return await self._serper(query, max_results, time_range)
        if provider == "serpapi":
            return await self._serpapi(query, max_results, time_range)
        if provider == "brave_api":
            return await self._brave(query, max_results, language, time_range)
        if provider == "parallel":
            return await self._parallel(query, max_results)
        if provider in PROVIDER_ENDPOINT_ENV:
            return await self._generic_endpoint(provider, query, max_results)
        if provider == "jina":
            return await self._jina(query, max_results)
        if provider == "linkup":
            return await self._linkup(query, max_results)
        if provider == "kagi":
            return await self._kagi(query, max_results)
        if provider == "firecrawl":
            return await self._firecrawl(query, max_results)
        return await self._perplexity(query, max_results)

    async def _request(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        if self._client is not None:
            response = await self._client.request(method, url, **kwargs)
            response.raise_for_status()
            return response
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.request(method, url, **kwargs)
            response.raise_for_status()
            return response

    async def _tavily(self, query, max_results, language, time_range):
        payload: dict[str, Any] = {
            "query": query,
            "max_results": min(max_results, 20),
            "include_raw_content": False,
        }
        if language:
            payload["country"] = language.split("-", 1)[0]
        if time_range:
            payload["topic"] = "news" if time_range in {"day", "week"} else "general"
        response = await self._request(
            "POST",
            os.getenv("TAVILY_SEARCH_ENDPOINT") or "https://api.tavily.com/search",
            headers={"Authorization": f"Bearer {os.environ['TAVILY_API_KEY']}"},
            json=payload,
        )
        return [
            {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("content", "")}
            for item in response.json().get("results", [])[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _exa(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("EXA_SEARCH_ENDPOINT") or "https://api.exa.ai/search",
            headers={"x-api-key": os.environ["EXA_API_KEY"]},
            json={"query": query, "numResults": min(max_results, 100), "contents": {"highlights": {"query": query}}},
        )
        return [
            {
                "title": item.get("title", ""),
                "url": item.get("url", ""),
                "snippet": " ".join(item.get("highlights", []) or []),
            }
            for item in response.json().get("results", [])[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _serper(self, query, max_results, time_range):
        payload: dict[str, Any] = {"q": query, "num": min(max_results, 100)}
        if time_range:
            payload["tbs"] = {"day": "qdr:d", "week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}[time_range]
        response = await self._request(
            "POST",
            os.getenv("SERPER_SEARCH_ENDPOINT") or "https://google.serper.dev/search",
            headers={"X-API-KEY": os.environ["SERPER_API_KEY"]},
            json=payload,
        )
        return [
            {"title": item.get("title", ""), "url": item.get("link", ""), "snippet": item.get("snippet", "")}
            for item in response.json().get("organic", [])[:max_results]
            if isinstance(item, dict) and item.get("link")
        ]

    async def _serpapi(self, query, max_results, time_range):
        params: dict[str, Any] = {
            "engine": "google",
            "q": query,
            "api_key": os.environ["SERPAPI_API_KEY"],
            "num": min(max_results, 100),
        }
        if time_range:
            params["tbs"] = {"day": "qdr:d", "week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}[time_range]
        response = await self._request(
            "GET",
            os.getenv("SERPAPI_SEARCH_ENDPOINT") or "https://serpapi.com/search.json",
            params=params,
        )
        return [
            {"title": item.get("title", ""), "url": item.get("link", ""), "snippet": item.get("snippet", "")}
            for item in response.json().get("organic_results", [])[:max_results]
            if isinstance(item, dict) and item.get("link")
        ]

    async def _brave(self, query, max_results, language, time_range):
        params: dict[str, Any] = {"q": query, "count": min(max_results, 20), "result_filter": "web"}
        if time_range:
            params["freshness"] = {"day": "pd", "week": "pw", "month": "pm", "year": "py"}[time_range]
        headers = {"X-Subscription-Token": os.environ["BRAVE_SEARCH_API_KEY"], "Accept": "application/json"}
        if language:
            headers["Accept-Language"] = language
        response = await self._request(
            "GET",
            os.getenv("BRAVE_SEARCH_ENDPOINT") or "https://api.search.brave.com/res/v1/web/search",
            headers=headers,
            params=params,
        )
        data = response.json().get("web", {}).get("results", [])
        return [
            {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("description", "")}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _jina(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("JINA_SEARCH_ENDPOINT") or "https://s.jina.ai/",
            headers={"Authorization": f"Bearer {os.environ['JINA_API_KEY']}", "Accept": "application/json"},
            json={"q": query, "count": min(max_results, 100), "respondWith": "no-content"},
        )
        payload = response.json()
        data = payload.get("data", payload) if isinstance(payload, dict) else payload
        if isinstance(data, dict):
            data = data.get("results", data.get("sources", data.get("items", [])))
        if not isinstance(data, list):
            return []
        return [
            {"title": item.get("title", item.get("name", "")), "url": item.get("url", item.get("link", "")), "snippet": item.get("content", item.get("snippet", ""))}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url", item.get("link", ""))
        ]

    async def _linkup(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("LINKUP_SEARCH_ENDPOINT") or "https://api.linkup.so/v1/search",
            headers={"Authorization": f"Bearer {os.environ['LINKUP_API_KEY']}", "Accept": "application/json"},
            json={"q": query, "depth": "standard", "outputType": "searchResults", "maxResults": max_results},
        )
        payload = response.json()
        data = payload.get("results", payload.get("sources", [])) if isinstance(payload, dict) else []
        return [
            {"title": item.get("name", item.get("title", "")), "url": item.get("url", ""), "snippet": item.get("content", item.get("snippet", ""))}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _kagi(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("KAGI_SEARCH_ENDPOINT") or "https://kagi.com/api/v1/search",
            headers={"Authorization": f"Bearer {os.environ['KAGI_API_KEY']}", "Accept": "application/json"},
            json={"query": query, "workflow": "search"},
        )
        payload = response.json()
        data = payload.get("data", {}) if isinstance(payload, dict) else {}
        if isinstance(data, dict):
            data = data.get("search", data.get("results", data.get("items", [])))
        return [
            {"title": item.get("title", item.get("t", "")), "url": item.get("url", ""), "snippet": item.get("snippet", item.get("snippet_highlighted", ""))}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _firecrawl(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("FIRECRAWL_SEARCH_ENDPOINT") or "https://api.firecrawl.dev/v2/search",
            headers={"Authorization": f"Bearer {os.environ['FIRECRAWL_API_KEY']}", "Content-Type": "application/json"},
            json={"query": query, "limit": max_results, "scrapeOptions": {"formats": [{"type": "markdown"}]}},
        )
        payload = response.json()
        data = payload.get("data", []) if isinstance(payload, dict) else []
        if isinstance(data, dict):
            data = data.get("web", data.get("results", []))
        return [
            {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("markdown", item.get("description", ""))}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _perplexity(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("PERPLEXITY_SEARCH_ENDPOINT") or "https://api.perplexity.ai/chat/completions",
            headers={"Authorization": f"Bearer {os.environ['PERPLEXITY_API_KEY']}"},
            json={
                "model": os.getenv("PERPLEXITY_MODEL") or "sonar",
                "messages": [{"role": "user", "content": query}],
                "return_citations": True,
            },
        )
        payload = response.json()
        citations = payload.get("citations", [])[:max_results] if isinstance(payload, dict) else []
        choices = payload.get("choices", []) if isinstance(payload, dict) else []
        answer = choices[0].get("message", {}).get("content", "") if choices else ""
        return [
            {"title": f"Perplexity citation {index + 1}", "url": url, "snippet": answer}
            for index, url in enumerate(citations)
            if url
        ]

    async def _parallel(self, query, max_results):
        response = await self._request(
            "POST",
            os.getenv("PARALLEL_SEARCH_ENDPOINT") or "https://api.parallel.ai/v1/search",
            headers={"x-api-key": os.environ["PARALLEL_API_KEY"]},
            json={"objective": query, "max_results": max_results},
        )
        return [
            {"title": item.get("title", ""), "url": item.get("url", ""), "snippet": item.get("excerpt", item.get("description", ""))}
            for item in response.json().get("results", [])[:max_results]
            if isinstance(item, dict) and item.get("url")
        ]

    async def _generic_endpoint(self, provider, query, max_results):
        endpoint = os.getenv(PROVIDER_ENDPOINT_ENV[provider])
        response = await self._request(
            "POST",
            endpoint,
            headers={"Authorization": f"Bearer {os.environ[PROVIDER_ENV[provider]]}"},
            json={"query": query, "max_results": max_results},
        )
        payload = response.json()
        data = payload.get("results", payload.get("data", [])) if isinstance(payload, dict) else []
        return [
            {"title": item.get("title", ""), "url": item.get("url", item.get("link", "")), "snippet": item.get("snippet", item.get("content", ""))}
            for item in data[:max_results]
            if isinstance(item, dict) and item.get("url", item.get("link", ""))
        ]
