"""Abstract base class for search backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional


@dataclass
class SearchResult:
    title: str
    url: str
    snippet: str
    source: str  # backend name
    rank: int = 0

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
        language: Optional[str] = None,
        time_range: Optional[str] = None,
        include_domains: Optional[list[str]] = None,
        exclude_domains: Optional[list[str]] = None,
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
