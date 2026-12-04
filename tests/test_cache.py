"""Unit tests for SQLite cache — structured data storage + smart TTL."""

import os
import tempfile

import pytest

from searchlight.cache.sqlite import SearchCache, normalize_cache_url


@pytest.fixture
async def cache():
    with tempfile.NamedTemporaryFile(suffix=".sqlite3", delete=False) as f:
        db_path = f.name
    c = SearchCache(db_path=db_path, ttl_hours=1, max_size_mb=1)
    yield c
    await c.close()
    os.unlink(db_path)


class TestSearchCacheStructured:
    @pytest.mark.asyncio
    async def test_set_and_get_dict(self, cache):
        data = {"results": [{"title": "Test", "url": "https://example.com"}], "backend": "native:bing_intl", "elapsed_ms": 1000}
        await cache.set("test:key1", data)
        result = await cache.get("test:key1")
        assert result is not None
        assert result["backend"] == "native:bing_intl"
        assert len(result["results"]) == 1

    @pytest.mark.asyncio
    async def test_get_missing_key(self, cache):
        result = await cache.get("nonexistent")
        assert result is None

    @pytest.mark.asyncio
    async def test_ttl_expiry(self, cache):
        import time

        await cache.set("test:expired", {"data": "old"})
        db = await cache._connect()
        await db.execute("UPDATE cache SET created_at = ? WHERE key = ?", (time.time() - 7200, "test:expired"))
        await db.commit()
        result = await cache.get("test:expired")
        assert result is None

    @pytest.mark.asyncio
    async def test_smart_ttl_time_sensitive(self, cache):
        import time

        await cache.set("test:ts", {"data": "data"})
        db = await cache._connect()
        await db.execute("UPDATE cache SET created_at = ? WHERE key = ?", (time.time() - 7200, "test:ts"))
        await db.commit()
        result = await cache.get("test:ts", "search", time_range="day")
        assert result is None

    @pytest.mark.asyncio
    async def test_smart_ttl_default(self, cache):
        import time

        await cache.set("test:def", {"data": "data"})
        db = await cache._connect()
        await db.execute("UPDATE cache SET created_at = ? WHERE key = ?", (time.time() - 1800, "test:def"))
        await db.commit()
        result = await cache.get("test:def")
        assert result is not None

    @pytest.mark.asyncio
    async def test_clear(self, cache):
        await cache.set("test:1", {"data": "data1"})
        await cache.set("test:2", {"data": "data2"})
        count = await cache.clear()
        assert count == 2
        assert await cache.get("test:1") is None

    @pytest.mark.asyncio
    async def test_stats(self, cache):
        await cache.set("test:1", {"data": "data1"})
        stats = await cache.stats()
        assert stats["entries"] == 1
        assert stats["total_size_mb"] >= 0

    @pytest.mark.asyncio
    async def test_make_key(self):
        key1 = SearchCache._make_key("search", query="python", max_results=10)
        key2 = SearchCache._make_key("search", query="python", max_results=10)
        key3 = SearchCache._make_key("search", query="python", max_results=5)
        assert key1 == key2
        assert key1 != key3

    @pytest.mark.asyncio
    async def test_make_key_includes_backend(self):
        key1 = SearchCache._make_key("search", query="python", backend="auto")
        key2 = SearchCache._make_key("search", query="python", backend="google")
        assert key1 != key2

    @pytest.mark.asyncio
    async def test_json_roundtrip(self, cache):
        """Complex data should survive JSON serialization roundtrip."""
        data = {
            "results": [
                {"title": "Test & <Special>", "url": "https://example.com?a=1&b=2", "snippet": "Hello\nWorld"}
            ],
            "backend": "native:bing_intl",
            "elapsed_ms": 1234,
        }
        await cache.set("test:json", data)
        result = await cache.get("test:json")
        assert result == data


class TestCacheUrlNormalization:
    def test_normalizes_scheme_host_fragment_and_default_port(self):
        assert (
            normalize_cache_url("HTTPS://Example.COM:443/A/b?x=1#frag")
            == "https://example.com/A/b?x=1"
        )

    def test_keeps_non_default_port_and_query(self):
        assert (
            normalize_cache_url("http://example.com:8080/x?q=1")
            == "http://example.com:8080/x?q=1"
        )

    def test_strips_userinfo(self):
        assert normalize_cache_url("https://user:pass@example.com/a") == "https://example.com/a"

    def test_passes_through_non_url(self):
        assert normalize_cache_url("not a url") == "not a url"

    def test_equivalent_urls_share_key(self):
        first = SearchCache._make_key(
            "read", url=normalize_cache_url("https://Example.com/a#x"), max_length=1, mode="full"
        )
        second = SearchCache._make_key(
            "read",
            url=normalize_cache_url("https://example.com:443/a"),
            max_length=1,
            mode="full",
        )
        assert first == second

    def test_read_cache_keys_separate_modes(self):
        url = normalize_cache_url("https://example.com/article")
        preview = SearchCache._make_key("read", url=url, max_length=10000, mode="preview")
        full = SearchCache._make_key("read", url=url, max_length=10000, mode="full")
        assert preview != full
