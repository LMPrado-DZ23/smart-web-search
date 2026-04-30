"""Health check utilities for Searchlight backends."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from searchlight.search.base import SearchBackend

logger = logging.getLogger("searchlight.utils.health")


async def check_all_backends(backend: "SearchBackend") -> dict:
    """Run health check on the backend. Returns backend health dict."""
    try:
        return await backend.health_check()
    except Exception as e:
        return {"error": str(e)}
