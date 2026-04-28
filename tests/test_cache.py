"""Unit tests for SQLite cache."""

import pytest
import tempfile
import os

from searchlight.cache.sqlite import SearchCache


@pytest.fixture
async def cache():
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as f:
        db_path = f.name
    c = SearchCache(db_path=db_path, ttl_hours=1, max_size_mb=1)
    yield c
    await c.close()
    os.unlink(db_path)


class TestSearchCache:
    @pytest.mark.asyncio
    async def test_set_and_get(self, cache):
        await cache.set("test:key1", "hello world")
        result = await cache.get("test:key1")
        assert result == "hello world"

    @pytest.mark.asyncio
    async def test_get_missing_key(self, cache):
        result = await cache.get("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_ttl_expiry(self, cache):
        # Create cache with 0 TTL (immediate expiry)
        import time
        await cache.set("test:expired", "old data")
        # Manually set created_at to past
        db = await cache._connect()
        await db.execute(
            "UPDATE cache SET created_at = ? WHERE key = ?",
            (time.time() - 7200, "test:expired"),  # 2 hours ago
        )
        await db.commit()
        result = await cache.get("test:expired")
        assert result is None

    @pytest.mark.asyncio
    async def test_clear(self, cache):
        await cache.set("test:1", "data1")
        await cache.set("test:2", "data2")
        count = await cache.clear()
        assert count == 2
        assert await cache.get("test:1") is None

    @pytest.mark.asyncio
    async def test_stats(self, cache):
        await cache.set("test:1", "data1")
        stats = await cache.stats()
        assert stats["entries"] == 1
        assert stats["total_size_mb"] >= 0

    @pytest.mark.asyncio
    async def test_make_key(self):
        key1 = SearchCache._make_key("search", query="python", max_results=10)
        key2 = SearchCache._make_key("search", query="python", max_results=10)
        key3 = SearchCache._make_key("search", query="python", max_results=5)
        assert key1 == key2  # Same params = same key
        assert key1 != key3  # Different params = different key
