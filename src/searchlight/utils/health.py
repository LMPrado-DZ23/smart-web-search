"""Health check utilities for Searchlight backends."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from searchlight.search.base import SearchBackend

logger = logging.getLogger("searchlight.utils.health")


async def check_all_backends(backends: list["SearchBackend"]) -> list[dict]:
    """Run health checks on all backends concurrently."""
    tasks = [backend.health_check() for backend in backends]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    output = []
    for r in results:
        if isinstance(r, Exception):
            output.append({"name": "unknown", "available": False, "error": str(r)})
        else:
            output.append(r)
    return output
