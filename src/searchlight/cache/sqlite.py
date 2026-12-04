"""SQLite cache layer for search results and web content.

Uses WAL mode for concurrent access. LRU eviction when size limit is reached.
Smart TTL: shorter TTL for time-sensitive queries, longer for page reads.
Hot entry extension: frequently accessed entries get TTL refreshed.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import aiosqlite

logger = logging.getLogger("searchlight.cache")


def normalize_cache_url(url: str) -> str:
    """Normalize a URL for cache keys.

    Lowercases scheme/host, removes the fragment, drops default ports and
    discards userinfo so equivalent public URLs share one entry and credentials
    never influence (or leak through) a key. Path case, query and non-default
    ports are preserved.
    """
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    if not parts.scheme or not parts.netloc:
        return url
    host = (parts.hostname or "").lower()
    if not host:
        return url
    scheme = parts.scheme.lower()
    port = parts.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = host if port is None else f"{host}:{port}"
    return urlunsplit((scheme, netloc, parts.path or "/", parts.query, ""))

CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY,
    data TEXT NOT NULL,
    created_at REAL NOT NULL,
    last_accessed REAL NOT NULL,
    access_count INTEGER DEFAULT 1,
    size_bytes INTEGER DEFAULT 0
)
"""

CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_last_accessed ON cache(last_accessed)
"""

# Hot entry threshold: if accessed more than this, refresh TTL
HOT_ACCESS_THRESHOLD = 3


class SearchCache:
    """Async SQLite cache with smart TTL, hot entry extension, and LRU eviction."""

    def __init__(self, db_path: str, ttl_hours: int = 24, max_size_mb: int = 100):
        self.db_path = db_path
        self.default_ttl_seconds = ttl_hours * 3600
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self._db: aiosqlite.Connection | None = None

    async def _connect(self) -> aiosqlite.Connection:
        if self._db is None:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            self._db = await aiosqlite.connect(self.db_path)
            await self._db.execute("PRAGMA journal_mode=WAL")
            await self._db.execute("PRAGMA busy_timeout=5000")
            await self._db.execute(CREATE_TABLE_SQL)
            await self._db.execute(CREATE_INDEX_SQL)
            await self._db.commit()
        return self._db

    @staticmethod
    def _make_key(prefix: str, **kwargs) -> str:
        """Generate a cache key from prefix and keyword arguments."""
        serialized = json.dumps(kwargs, sort_keys=True)
        h = hashlib.sha256(serialized.encode()).hexdigest()[:16]
        return f"{prefix}:{h}"

    def _get_ttl(self, prefix: str, **kwargs) -> float:
        """Smart TTL based on query type.

        - time_range=day/week: 1 hour
        - web_read: 48 hours
        - default: configured TTL
        """
        time_range = kwargs.get("time_range")
        if time_range in ("day", "week"):
            return 1 * 3600  # 1 hour
        if prefix == "read":
            return 48 * 3600  # 48 hours
        return self.default_ttl_seconds

    async def get(self, key: str, prefix: str = "", **kwargs) -> dict[str, Any] | None:
        """Get a cached entry as dict. Returns None if not found or expired.

        Hot entries (access_count > threshold) get their TTL refreshed.
        """
        db = await self._connect()
        now = time.time()
        ttl = self._get_ttl(prefix, **kwargs)

        cursor = await db.execute(
            "SELECT data, created_at, access_count FROM cache WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        data_str, created_at, access_count = row

        if now - created_at > ttl:
            await db.execute("DELETE FROM cache WHERE key = ?", (key,))
            await db.commit()
            return None

        # Update access stats
        await db.execute(
            "UPDATE cache SET last_accessed = ?, access_count = access_count + 1 WHERE key = ?",
            (now, key),
        )

        # Hot entry extension: refresh TTL for frequently accessed entries
        if access_count > HOT_ACCESS_THRESHOLD and (now - created_at) > ttl * 0.7:
            await db.execute("UPDATE cache SET created_at = ? WHERE key = ?", (now, key))

        await db.commit()

        return json.loads(data_str)

    async def set(self, key: str, data: dict[str, Any]) -> None:
        """Store a dict in cache as JSON."""
        db = await self._connect()
        now = time.time()
        data_str = json.dumps(data, ensure_ascii=False)
        size_bytes = len(data_str.encode("utf-8"))

        await db.execute(
            """INSERT OR REPLACE INTO cache (key, data, created_at, last_accessed, access_count, size_bytes)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (key, data_str, now, now, size_bytes),
        )
        await db.commit()

        await self._evict_if_needed()

    async def _evict_if_needed(self) -> None:
        """LRU eviction: remove oldest-accessed entries until under size limit."""
        db = await self._connect()
        cursor = await db.execute("SELECT SUM(size_bytes) FROM cache")
        row = await cursor.fetchone()
        total_size = row[0] or 0

        if total_size <= self.max_size_bytes:
            return

        while total_size > self.max_size_bytes * 0.8:
            cursor = await db.execute(
                "SELECT key, size_bytes FROM cache ORDER BY last_accessed ASC LIMIT 1"
            )
            oldest = await cursor.fetchone()
            if oldest is None:
                break
            key, size = oldest
            await db.execute("DELETE FROM cache WHERE key = ?", (key,))
            total_size -= size

        await db.commit()

    async def clear(self) -> int:
        """Clear all cache entries. Returns count of deleted entries."""
        db = await self._connect()
        cursor = await db.execute("SELECT COUNT(*) FROM cache")
        count = (await cursor.fetchone())[0]
        await db.execute("DELETE FROM cache")
        await db.commit()
        return count

    async def stats(self) -> dict:
        """Return cache statistics."""
        db = await self._connect()
        cursor = await db.execute("SELECT COUNT(*), SUM(size_bytes), SUM(access_count) FROM cache")
        row = await cursor.fetchone()
        count, total_size, total_accesses = row
        return {
            "entries": count or 0,
            "total_size_mb": round((total_size or 0) / 1024 / 1024, 2),
            "total_accesses": total_accesses or 0,
        }

    async def close(self) -> None:
        if self._db:
            await self._db.close()
            self._db = None
