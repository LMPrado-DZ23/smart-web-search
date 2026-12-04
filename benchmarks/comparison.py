"""Reusable metrics and provider adapters for the public comparison benchmark.

The module is deliberately conservative: a provider is marked ``not_configured``
unless its key/endpoint is present in the environment. It never prints or
serializes credentials.
"""

from __future__ import annotations

import asyncio
import os
import re
import time
from dataclasses import asdict, dataclass
from math import log2
from typing import Any
from urllib.parse import urlsplit

import httpx

from searchlight.search.base import SearchResult
from searchlight.search.native import NativeBackend


@dataclass(frozen=True)
class BenchmarkQuery:
    id: str
    language: str
    query: str
    relevant_domains: tuple[str, ...]


@dataclass
class ProviderResponse:
    provider: str
    status: str
    results: list[SearchResult]
    latency_ms: int = 0
    extracted_count: int = 0
    citation_count: int = 0
    error: str | None = None
    estimated_cost_usd: float | None = None


def provider_env_key(provider: str) -> str:
    return provider.upper().replace("-", "_")


INVALID_PLAN_LABELS = {"", "0", "0.0", "unknown", "n/a", "na", "none", "null"}


def valid_plan_label(value: str | None) -> bool:
    """Require an actual plan label; zero is valid for cost, not plan identity."""
    return bool(value and value.strip().lower() not in INVALID_PLAN_LABELS)


def response_status(exc: Exception) -> str:
    """Map HTTP failures to explicit benchmark states without exposing bodies."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in {401, 403}:
            return "blocked_by_auth"
        if status == 429:
            return "rate_limited"
        if status == 408 or 500 <= status <= 599:
            return "transient_error"
    return "error"


def response_error(exc: Exception) -> str:
    """Return a redacted diagnostic label without serializing response bodies."""
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP_{exc.response.status_code}"
    return type(exc).__name__


def domain_of(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


def _domain_match(actual: str, expected: str) -> bool:
    return actual == expected or actual.endswith(f".{expected}")


def precision_at_k(results: list[SearchResult], relevant_domains: tuple[str, ...], k: int) -> float:
    ranked = results[:k]
    if not ranked:
        return 0.0
    hits = sum(any(_domain_match(domain_of(item.url), target) for target in relevant_domains) for item in ranked)
    return hits / len(ranked)


def recall_at_k(results: list[SearchResult], relevant_domains: tuple[str, ...], k: int) -> float:
    found = {domain_of(item.url) for item in results[:k]}
    hits = sum(any(_domain_match(actual, target) for actual in found) for target in relevant_domains)
    return hits / len(relevant_domains) if relevant_domains else 0.0


def ndcg_at_k(results: list[SearchResult], relevant_domains: tuple[str, ...], k: int) -> float:
    found_targets: set[str] = set()
    relevant = []
    for item in results[:k]:
        matched = next((target for target in relevant_domains if _domain_match(domain_of(item.url), target)), None)
        relevant.append(matched is not None and matched not in found_targets)
        if matched:
            found_targets.add(matched)
    dcg = sum((1.0 / log2(index + 2)) for index, is_hit in enumerate(relevant) if is_hit)
    ideal_hits = min(k, len(relevant_domains))
    idcg = sum(1.0 / log2(index + 2) for index in range(ideal_hits))
    return dcg / idcg if idcg else 0.0


def score_response(response: ProviderResponse, case: BenchmarkQuery, k: int) -> dict[str, Any]:
    cost = response.estimated_cost_usd
    if cost is None and response.status == "ok":
        configured_cost = os.getenv(f"BENCHMARK_COST_{provider_env_key(response.provider)}_USD_PER_QUERY")
        if configured_cost:
            try:
                cost = float(configured_cost)
            except ValueError:
                cost = None
    return {
        "provider": response.provider,
        "query_id": case.id,
        "language": case.language,
        "status": response.status,
        "precision_at_k": round(precision_at_k(response.results, case.relevant_domains, k), 4),
        "recall_at_k": round(recall_at_k(response.results, case.relevant_domains, k), 4),
        "ndcg_at_k": round(ndcg_at_k(response.results, case.relevant_domains, k), 4),
        "coverage": round(recall_at_k(response.results, case.relevant_domains, k), 4),
        "result_count": len(response.results),
        "latency_ms": response.latency_ms,
        "extracted_count": response.extracted_count,
        "citation_count": response.citation_count or len(response.results),
        "estimated_cost_usd": cost,
        "error": response.error,
    }


class ProviderAdapter:
    name = "provider"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        raise NotImplementedError


class SearchlightAdapter(ProviderAdapter):
    name = "searchlight"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        started = time.monotonic()
        backend = NativeBackend()
        try:
            results = await backend.federated_search(query, max_results=max_results)
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=response_error(exc))


class HttpAdapter(ProviderAdapter):
    env_key: str = ""
    endpoint_env: str = ""

    def configured(self) -> bool:
        return bool(os.getenv(self.env_key) or os.getenv(self.endpoint_env))

    def auth_missing(self) -> bool:
        return bool(self.env_key and self.env_key != self.endpoint_env and os.getenv(self.endpoint_env) and not os.getenv(self.env_key))

    def ready(self) -> bool:
        return self.configured() and not self.auth_missing()

    def endpoint(self, default: str = "") -> str:
        """Use the documented default when CI exports an optional variable empty."""
        return os.getenv(self.endpoint_env) or default

    def missing_response(self) -> ProviderResponse:
        if self.auth_missing():
            return ProviderResponse(self.name, "blocked_by_auth", [], error=f"set {self.env_key}")
        return ProviderResponse(self.name, "not_configured", [], error=f"set {self.env_key}")


class BraveAdapter(HttpAdapter):
    name, env_key = "brave", "BRAVE_SEARCH_API_KEY"
    endpoint_env = "BRAVE_SEARCH_ENDPOINT"
    context_endpoint_env = "BRAVE_LLM_CONTEXT_ENDPOINT"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        endpoint = self.endpoint("https://api.search.brave.com/res/v1/web/search")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(
                    endpoint,
                    params={
                        "q": query,
                        "count": min(max_results, 20),
                        "result_filter": "web",
                        "text_decorations": "false",
                        "extra_snippets": "true",
                    },
                    headers={"X-Subscription-Token": os.environ[self.env_key], "Accept": "application/json"},
                )
                response.raise_for_status()
                payload = response.json()
            web = payload.get("web", {}) if isinstance(payload, dict) else {}
            data = web.get("results", []) if isinstance(web, dict) else []
            if not data and isinstance(payload, dict):
                data = payload.get("results", [])
            extracted = 0
            fallback_error = None
            if not data:
                context_endpoint = os.getenv(self.context_endpoint_env) or "https://api.search.brave.com/res/v1/llm/context"
                try:
                    async with httpx.AsyncClient(timeout=60) as context_client:
                        context_response = await context_client.get(
                            context_endpoint,
                            params={"q": query},
                            headers={"X-Subscription-Token": os.environ[self.env_key], "Accept": "application/json"},
                        )
                        context_response.raise_for_status()
                        context_payload = context_response.json()
                    data = (context_payload.get("grounding", {}).get("generic", []) if isinstance(context_payload, dict) else [])
                    extracted = sum(bool(item.get("snippets")) for item in data if isinstance(item, dict))
                except Exception as exc:
                    fallback_error = f"context_fallback_{response_error(exc)}"
            results = [
                SearchResult(
                    item.get("title", ""),
                    item.get("url", item.get("link", "")),
                    " ".join(
                        [
                            item.get("description", item.get("snippet", "")),
                            *item.get("extra_snippets", []),
                            *item.get("snippets", []),
                        ]
                    ).strip(),
                    self.name,
                    index + 1,
                )
                for index, item in enumerate(data[:max_results])
                if isinstance(item, dict) and item.get("url", item.get("link", ""))
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), extracted or len(results), error=fallback_error)
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=response_error(exc))


class TavilyAdapter(HttpAdapter):
    name, env_key = "tavily", "TAVILY_API_KEY"
    endpoint_env = "TAVILY_SEARCH_ENDPOINT"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        endpoint = self.endpoint("https://api.tavily.com/search")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(endpoint, headers={"Authorization": f"Bearer {os.environ[self.env_key]}"}, json={"query": query, "max_results": max_results, "include_raw_content": True})
                response.raise_for_status()
                data = response.json().get("results", [])
            results = [SearchResult(item.get("title", ""), item.get("url", ""), item.get("content", ""), self.name, index + 1) for index, item in enumerate(data)]
            extracted = sum(bool(item.get("raw_content")) for item in data)
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), extracted, len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=response_error(exc))


class ExaAdapter(HttpAdapter):
    name, env_key = "exa", "EXA_API_KEY"
    endpoint_env = "EXA_SEARCH_ENDPOINT"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        endpoint = self.endpoint("https://api.exa.ai/search")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(endpoint, headers={"x-api-key": os.environ[self.env_key]}, json={"query": query, "numResults": max_results, "contents": {"highlights": {"query": query}}})
                response.raise_for_status()
                data = response.json().get("results", [])
            results = [SearchResult(item.get("title", ""), item.get("url", ""), " ".join(item.get("highlights", []) or []), self.name, index + 1) for index, item in enumerate(data)]
            extracted = sum(bool(item.get("text") or item.get("highlights")) for item in data)
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), extracted, len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=response_error(exc))


class SearxngAdapter(HttpAdapter):
    name, endpoint_env = "searxng", "SEARXNG_URL"
    env_key = "SEARXNG_URL"

    def configured(self) -> bool:
        return bool(os.getenv(self.endpoint_env))

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            endpoint = os.environ[self.endpoint_env].rstrip("/") + "/search"
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(endpoint, params={"q": query, "format": "json", "language": "all"})
                response.raise_for_status()
                data = response.json().get("results", [])[:max_results]
            results = [SearchResult(item.get("title", ""), item.get("url", ""), item.get("content", ""), self.name, index + 1) for index, item in enumerate(data)]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class SerperAdapter(HttpAdapter):
    name, env_key = "serper", "SERPER_API_KEY"
    endpoint_env = "SERPER_SEARCH_ENDPOINT"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        endpoint = self.endpoint("https://google.serper.dev/search")
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(endpoint, headers={"X-API-KEY": os.environ[self.env_key]}, json={"q": query, "num": max_results})
                response.raise_for_status()
                data = response.json().get("organic", [])[:max_results]
            results = [SearchResult(item.get("title", ""), item.get("link", ""), item.get("snippet", ""), self.name, index + 1) for index, item in enumerate(data)]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class SerpApiAdapter(HttpAdapter):
    """Official SerpApi Google engine adapter."""

    name, env_key = "serpapi", "SERPAPI_API_KEY"
    endpoint_env = "SERPAPI_SEARCH_ENDPOINT"
    default_endpoint = "https://serpapi.com/search"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(
                    self.endpoint(self.default_endpoint),
                    params={"engine": "google", "q": query, "api_key": os.environ[self.env_key], "num": max_results, "output": "json"},
                )
                response.raise_for_status()
                data = response.json().get("organic_results", [])[:max_results]
            results = [
                SearchResult(item.get("title", ""), item.get("link", ""), item.get("snippet", ""), self.name, index + 1)
                for index, item in enumerate(data)
                if isinstance(item, dict) and item.get("link")
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class GoogleCustomSearchAdapter(HttpAdapter):
    """Official Google Programmable Search / Custom Search JSON adapter."""

    name = "google-custom-search"
    env_key = "GOOGLE_CSE_API_KEY"
    endpoint_env = "GOOGLE_CSE_SEARCH_ENDPOINT"
    cx_env = "GOOGLE_CSE_CX"
    default_endpoint = "https://www.googleapis.com/customsearch/v1"

    def configured(self) -> bool:
        return bool(os.getenv(self.env_key) and os.getenv(self.cx_env))

    def ready(self) -> bool:
        return self.configured()

    def missing_response(self) -> ProviderResponse:
        return ProviderResponse(
            self.name,
            "not_configured",
            [],
            error=f"set {self.env_key} and {self.cx_env}",
        )

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(
                    self.endpoint(self.default_endpoint),
                    params={
                        "key": os.environ[self.env_key],
                        "cx": os.environ[self.cx_env],
                        "q": query,
                        "num": min(max_results, 10),
                    },
                )
                response.raise_for_status()
                data = response.json().get("items", [])[:max_results]
            results = [
                SearchResult(
                    item.get("title", ""),
                    item.get("link", ""),
                    item.get("snippet", ""),
                    self.name,
                    index + 1,
                )
                for index, item in enumerate(data)
                if isinstance(item, dict) and item.get("link")
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class ParallelAdapter(HttpAdapter):
    name, env_key = "parallel", "PARALLEL_API_KEY"
    endpoint_env = "PARALLEL_SEARCH_ENDPOINT"
    default_endpoint = "https://api.parallel.ai/v1/search"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers={"x-api-key": os.environ[self.env_key]},
                    json={"objective": query, "max_results": max_results},
                )
                response.raise_for_status()
                payload = response.json()
            data = payload.get("results", [])
            results = [SearchResult(item.get("title", ""), item.get("url", ""), item.get("excerpt", item.get("description", "")), self.name, index + 1) for index, item in enumerate(data) if item.get("url")]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class DuckDuckGoInstantAdapter(ProviderAdapter):
    """Complementary factual endpoint; not a full web-SERP provider."""

    name = "duckduckgo-instant-answer"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.get("https://api.duckduckgo.com/", params={"q": query, "format": "json", "no_html": 1, "no_redirect": 1})
                response.raise_for_status()
                payload = response.json()
            results = []
            if payload.get("AbstractURL"):
                results.append(SearchResult(payload.get("Heading", query), payload["AbstractURL"], payload.get("AbstractText", ""), self.name, 1))
            for item in payload.get("RelatedTopics", []):
                if len(results) >= max_results:
                    break
                if item.get("FirstURL"):
                    results.append(SearchResult(item.get("Text", ""), item["FirstURL"], item.get("Text", ""), self.name, len(results) + 1))
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class GenericEndpointAdapter(HttpAdapter):
    """Experimental adapter for MCP/API wrappers with a documented JSON endpoint.

    The parser accepts common ``results``/``data`` arrays. A provider-specific
    adapter should replace this when its contract is known; no score is implied
    by having an endpoint variable configured.
    """

    endpoint_env = ""
    env_key = ""
    default_endpoint = ""

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            headers = {"Authorization": f"Bearer {os.environ[self.env_key]}"} if os.getenv(self.env_key) else {}
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers=headers,
                    json={"query": query, "max_results": max_results},
                )
                response.raise_for_status()
                payload = response.json()
            data = payload.get("results", payload.get("data", [])) if isinstance(payload, dict) else []
            results = []
            for index, item in enumerate(data[:max_results]):
                if not isinstance(item, dict):
                    continue
                url = item.get("url", item.get("link", ""))
                if url:
                    results.append(SearchResult(item.get("title", ""), url, item.get("snippet", item.get("content", "")), self.name, index + 1))
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class FirecrawlAdapter(HttpAdapter):
    name, env_key = "firecrawl", "FIRECRAWL_API_KEY"
    endpoint_env = "FIRECRAWL_SEARCH_ENDPOINT"
    default_endpoint = "https://api.firecrawl.dev/v2/search"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                request = {
                    "query": query,
                    "limit": max_results,
                    "scrapeOptions": {"formats": [{"type": "markdown"}]},
                }
                for attempt in range(3):
                    response = await client.post(
                        self.endpoint(self.default_endpoint),
                        headers={"Authorization": f"Bearer {os.environ[self.env_key]}", "Content-Type": "application/json"},
                        json=request,
                    )
                    if getattr(response, "status_code", 200) != 429 or attempt == 2:
                        break
                    retry_after = getattr(response, "headers", {}).get("retry-after")
                    try:
                        delay = min(10.0, max(0.0, float(retry_after))) if retry_after else 2.0**attempt
                    except (TypeError, ValueError):
                        delay = 2.0**attempt
                    await asyncio.sleep(delay)
                response.raise_for_status()
                payload = response.json()
            data = payload.get("data", []) if isinstance(payload, dict) else []
            if isinstance(data, dict):
                data = data.get("web", data.get("results", []))
            results = [
                SearchResult(
                    item.get("title", ""),
                    item.get("url", ""),
                    item.get("markdown", item.get("description", "")),
                    self.name,
                    index + 1,
                )
                for index, item in enumerate(data[:max_results])
                if isinstance(item, dict) and item.get("url")
            ]
            extracted = sum(bool(item.get("markdown") or item.get("summary")) for item in data[:max_results] if isinstance(item, dict))
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), extracted, len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class KagiAdapter(HttpAdapter):
    name, env_key = "kagi", "KAGI_API_KEY"
    endpoint_env = "KAGI_SEARCH_ENDPOINT"
    default_endpoint = "https://kagi.com/api/v1/search"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers={"Authorization": f"Bearer {os.environ[self.env_key]}", "Content-Type": "application/json", "Accept": "application/json"},
                    json={"query": query, "workflow": "search"},
                )
                response.raise_for_status()
                payload = response.json()
            data = payload.get("data", {}) if isinstance(payload, dict) else {}
            if isinstance(data, dict):
                data = data.get("search", data.get("results", data.get("items", [])))
            results = [
                SearchResult(
                    item.get("title", item.get("t", "")),
                    item.get("url", ""),
                    item.get("snippet", item.get("snippet_highlighted", "")),
                    self.name,
                    index + 1,
                )
                for index, item in enumerate(data[:max_results])
                if isinstance(item, dict) and item.get("url")
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class JinaAdapter(HttpAdapter):
    """Official Jina Search API adapter using its structured JSON response."""

    name, env_key = "jina", "JINA_API_KEY"
    endpoint_env = "JINA_SEARCH_ENDPOINT"
    default_endpoint = "https://s.jina.ai/"

    @staticmethod
    def _items(payload: Any) -> list[dict[str, Any]]:
        data = payload.get("data", payload) if isinstance(payload, dict) else payload
        if isinstance(data, dict):
            data = data.get("results", data.get("sources", data.get("items", [])))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, str):
            return [{"title": title, "url": url, "content": title} for title, url in re.findall(r"(?:^|\n)\s*(?:[-*]\s*)?\[([^\]]+)\]\((https?://[^)]+)\)", data)]
        return []

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers={"Authorization": f"Bearer {os.environ[self.env_key]}", "Accept": "application/json", "Content-Type": "application/json"},
                    json={"q": query, "count": max_results, "respondWith": "no-content"},
                )
                response.raise_for_status()
                data = self._items(response.json())[:max_results]
            results = [
                SearchResult(item.get("title", item.get("name", "")), item.get("url", item.get("link", "")), item.get("content", item.get("snippet", "")), self.name, index + 1)
                for index, item in enumerate(data)
                if item.get("url", item.get("link", ""))
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class LinkupAdapter(HttpAdapter):
    """Official Linkup Search API adapter in searchResults mode."""

    name, env_key = "linkup", "LINKUP_API_KEY"
    endpoint_env = "LINKUP_SEARCH_ENDPOINT"
    default_endpoint = "https://api.linkup.so/v1/search"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers={"Authorization": f"Bearer {os.environ[self.env_key]}", "Accept": "application/json", "Content-Type": "application/json"},
                    json={"q": query, "depth": "standard", "outputType": "searchResults", "maxResults": max_results},
                )
                response.raise_for_status()
                payload = response.json()
            data = payload.get("results", payload.get("sources", [])) if isinstance(payload, dict) else []
            results = [
                SearchResult(item.get("name", item.get("title", "")), item.get("url", ""), item.get("content", item.get("snippet", "")), self.name, index + 1)
                for index, item in enumerate(data[:max_results])
                if isinstance(item, dict) and item.get("url")
            ]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), len(results), len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class PerplexityAdapter(GenericEndpointAdapter):
    name, env_key = "perplexity", "PERPLEXITY_API_KEY"
    endpoint_env = "PERPLEXITY_SEARCH_ENDPOINT"
    default_endpoint = "https://api.perplexity.ai/chat/completions"

    async def search(self, query: str, max_results: int) -> ProviderResponse:
        if not self.ready():
            return self.missing_response()
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                response = await client.post(
                    self.endpoint(self.default_endpoint),
                    headers={"Authorization": f"Bearer {os.environ[self.env_key]}"},
                    json={
                        "model": os.getenv("PERPLEXITY_MODEL") or "sonar",
                        "messages": [{"role": "user", "content": query}],
                        "return_citations": True,
                    },
                )
                response.raise_for_status()
                payload = response.json()
            citations = payload.get("citations", [])[:max_results]
            answer = ""
            choices = payload.get("choices", [])
            if choices:
                answer = choices[0].get("message", {}).get("content", "")
            results = [SearchResult(f"Perplexity citation {index + 1}", url, answer, self.name, index + 1) for index, url in enumerate(citations) if url]
            return ProviderResponse(self.name, "ok", results, int((time.monotonic() - started) * 1000), 1 if answer else 0, len(results))
        except Exception as exc:
            return ProviderResponse(self.name, response_status(exc), [], int((time.monotonic() - started) * 1000), error=type(exc).__name__)


class OpenWebSearchAdapter(GenericEndpointAdapter):
    name, env_key = "open-websearch", "OPEN_WEBSEARCH_API_KEY"
    endpoint_env = "OPEN_WEBSEARCH_ENDPOINT"


class AgentSearchAdapter(GenericEndpointAdapter):
    name, env_key = "agent-search", "AGENT_SEARCH_API_KEY"
    endpoint_env = "AGENT_SEARCH_ENDPOINT"


class JiroAdapter(GenericEndpointAdapter):
    name, env_key = "jiro", "JIRO_SEARCH_API_KEY"
    endpoint_env = "JIRO_SEARCH_ENDPOINT"


class LangSearchAdapter(GenericEndpointAdapter):
    name, env_key = "langsearch", "LANGSEARCH_API_KEY"
    endpoint_env = "LANGSEARCH_SEARCH_ENDPOINT"


class TinyFishAdapter(GenericEndpointAdapter):
    name, env_key = "tinyfish", "TINYFISH_API_KEY"
    endpoint_env = "TINYFISH_SEARCH_ENDPOINT"


class KeenableAdapter(GenericEndpointAdapter):
    name, env_key = "keenable", "KEENABLE_API_KEY"
    endpoint_env = "KEENABLE_SEARCH_ENDPOINT"


def adapters() -> list[ProviderAdapter]:
    """Return the providers in the public comparison matrix."""
    available = [
        SearchlightAdapter(),
        ParallelAdapter(),
        BraveAdapter(),
        TavilyAdapter(),
        ExaAdapter(),
        FirecrawlAdapter(),
        SearxngAdapter(),
        OpenWebSearchAdapter(),
        AgentSearchAdapter(),
        KagiAdapter(),
        PerplexityAdapter(),
        SerperAdapter(),
        SerpApiAdapter(),
        GoogleCustomSearchAdapter(),
        JinaAdapter(),
        LinkupAdapter(),
        JiroAdapter(),
        LangSearchAdapter(),
        TinyFishAdapter(),
        KeenableAdapter(),
        DuckDuckGoInstantAdapter(),
    ]
    selected = {item.strip() for item in os.getenv("SEARCHLIGHT_BENCHMARK_PROVIDERS", "").split(",") if item.strip()}
    return [adapter for adapter in available if not selected or adapter.name in selected]


def response_to_dict(response: ProviderResponse) -> dict[str, Any]:
    value = asdict(response)
    value["results"] = [asdict(item) for item in response.results]
    return value

