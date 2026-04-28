"""SQLite cache layer for search results and web content.

Uses WAL mode for concurrent access. LRU eviction when size limit is reached.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Optional

import aiosqlite

logger = logging.getLogger("searchlight.cache")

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


class SearchCache:
    """Async SQLite cache with TTL and LRU eviction."""

    def __init__(self, db_path: str, ttl_hours: int = 24, max_size_mb: int = 100):
        self.db_path = db_path
        self.ttl_seconds = ttl_hours * 3600
        self.max_size_bytes = max_size_mb * 1024 * 1024
        self._db: Optional[aiosqlite.Connection] = None

    async def _connect(self) -> aiosqlite.Connection:
        if self._db is None:
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
            self._db = await aiosqlite.connect(self.db_path)
            await self._db.execute("PRAGMA journal_mode=WAL")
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

    async def get(self, key: str) -> Optional[str]:
        """Get a cached value by key. Returns None if not found or expired."""
        db = await self._connect()
        now = time.time()

        cursor = await db.execute(
            "SELECT data, created_at FROM cache WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None

        data, created_at = row

        # Check TTL
        if now - created_at > self.ttl_seconds:
            await db.execute("DELETE FROM cache WHERE key = ?", (key,))
            await db.commit()
            return None

        # Update access stats (LRU tracking)
        await db.execute(
            "UPDATE cache SET last_accessed = ?, access_count = access_count + 1 WHERE key = ?",
            (now, key),
        )
        await db.commit()

        return data

    async def set(self, key: str, data: str) -> None:
        """Store a value in cache."""
        db = await self._connect()
        now = time.time()
        size_bytes = len(data.encode("utf-8"))

        await db.execute(
            """INSERT OR REPLACE INTO cache (key, data, created_at, last_accessed, access_count, size_bytes)
               VALUES (?, ?, ?, ?, 1, ?)""",
            (key, data, now, now, size_bytes),
        )
        await db.commit()

        # Evict if over size limit
        await self._evict_if_needed()

    async def _evict_if_needed(self) -> None:
        """LRU eviction: remove oldest-accessed entries until under size limit."""
        db = await self._connect()
        cursor = await db.execute("SELECT SUM(size_bytes) FROM cache")
        row = await cursor.fetchone()
        total_size = row[0] or 0

        if total_size <= self.max_size_bytes:
            return

        # Delete oldest accessed entries until under limit
        while total_size > self.max_size_bytes * 0.8:  # Evict to 80% capacity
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
        """Close the database connection."""
        if self._db:
            await self._db.close()
            self._db = None
