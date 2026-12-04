"""Abstract base class for search backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


class SearchError(Exception):
    """Raised when search fails with a sanitized, typed failure kind."""

    def __init__(
        self,
        message: str,
        tried_backends: list[str] | None = None,
        *,
        kind: str = "upstream",
        retryable: bool = True,
    ):
        super().__init__(message)
        self.tried_backends = tried_backends or []
        self.kind = kind
        self.retryable = retryable


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str  # e.g. "native:bing_intl", "native:baidu"
    rank: int = 0
    date: str | None = None
    cached: bool = False
    source_type: str = ""  # "Docs" | "Blog" | "Video" | "GitHub" | "Official" | "Q&A" | "Web"

    def to_markdown(self) -> str:
        return f"{self.rank}. **{self.title}**\n   {self.url}\n   {self.snippet}"


class SearchBackend(ABC):
    """Base class for all search backends."""

    name: str = "unknown"

    @abstractmethod
    async def search(
        self,
        query: str,
        max_results: int = 10,
        **kwargs,
    ) -> list[SearchResult]:
        """Execute a search query and return results."""
        ...

    @abstractmethod
    async def is_available(self) -> bool:
        """Check if this backend is currently available."""
        ...

    @abstractmethod
    async def health_check(self) -> dict:
        """Run a health check and return status dict."""
        ...
