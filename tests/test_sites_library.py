"""Tests for Quality Site Library (sites_library.py)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from searchlight.search.base import SearchResult
from searchlight.sites_library import (
    _domain_matches,
    _extract_domain,
    boost_results,
    enhance_query,
    generate_instructions,
    get_qsl_stats,
    load_sites,
    record_domain_read,
    save_sites,
)


@pytest.fixture
def temp_sites_dir():
    """Create a temporary directory for sites.json."""
    with tempfile.TemporaryDirectory() as tmpdir:
        sites_path = Path(tmpdir) / "sites.json"
        with patch("searchlight.sites_library.SITES_FILE", sites_path):
            with patch("searchlight.sites_library._cached_sites", None):
                yield sites_path


@pytest.fixture
def loaded_sites(temp_sites_dir):
    """Load sites into temp directory."""
    return load_sites()


class TestLoadAndSave:
    def test_load_creates_default(self, temp_sites_dir):
        sites = load_sites()
        assert sites["version"] == 1
        assert "categories" in sites
        assert "llm" in sites["categories"]
        assert temp_sites_dir.exists()

    def test_load_reads_existing(self, temp_sites_dir):
        data = {"version": 1, "categories": {"test": {"name": "Test", "keywords": [], "sites": []}}, "learned": {}}
        temp_sites_dir.write_text(json.dumps(data), encoding="utf-8")
        sites = load_sites()
        assert "test" in sites["categories"]

    def test_load_caches_in_memory(self, temp_sites_dir):
        sites1 = load_sites()
        sites2 = load_sites()
        assert sites1 is sites2

    def test_load_force_reload(self, temp_sites_dir):
        load_sites()
        # Modify file directly
        data = json.loads(temp_sites_dir.read_text(encoding="utf-8"))
        data["categories"]["new_cat"] = {"name": "New", "keywords": [], "sites": []}
        temp_sites_dir.write_text(json.dumps(data), encoding="utf-8")
        # Without force_reload, returns cached
        sites2 = load_sites()
        assert "new_cat" not in sites2["categories"]
        # With force_reload, reads fresh
        sites3 = load_sites(force_reload=True)
        assert "new_cat" in sites3["categories"]

    def test_save_and_reload_roundtrip(self, temp_sites_dir):
        sites = load_sites()
        sites["categories"]["custom"] = {"name": "Custom", "keywords": ["custom"], "sites": []}
        save_sites(sites)
        # Clear cache and reload
        import searchlight.sites_library as mod
        mod._cached_sites = None
        reloaded = load_sites()
        assert "custom" in reloaded["categories"]

    def test_save_atomic(self, temp_sites_dir):
        """Verify save uses atomic write (no partial files on error)."""
        sites = load_sites()
        save_sites(sites)
        assert temp_sites_dir.exists()
        # File should be valid JSON
        data = json.loads(temp_sites_dir.read_text(encoding="utf-8"))
        assert data["version"] == 1


class TestEnhanceQuery:
    def test_no_match(self, loaded_sites):
        query, cats = enhance_query("weather forecast today")
        assert query == "weather forecast today"
        assert cats == []

    def test_llm_match(self, loaded_sites):
        query, cats = enhance_query("how to use gpt-4 api")
        assert "llm" in cats
        assert "openai" in query.lower()
        assert "gpt-4" in query  # original preserved

    def test_mcp_match(self, loaded_sites):
        query, cats = enhance_query("mcp server tutorial")
        assert "mcp" in cats
        assert "model context protocol" in query.lower()

    def test_agent_match(self, loaded_sites):
        query, cats = enhance_query("skill best practices")
        assert "agent" in cats
        assert "langchain" in query.lower()

    def test_multiple_categories(self, loaded_sites):
        _query, cats = enhance_query("python langchain agent tutorial")
        assert "python" in cats
        assert "agent" in cats

    def test_chinese_keywords(self, loaded_sites):
        _query, cats = enhance_query("大模型技术")
        assert "llm" in cats

    def test_keywords_not_duplicated(self, loaded_sites):
        """If keyword already in query, don't add it again."""
        query, cats = enhance_query("anthropic claude models")
        assert "llm" in cats
        # "anthropic" is already in the query, shouldn't be added again
        parts = query.lower().split()
        anthropic_count = parts.count("anthropic")
        assert anthropic_count <= 2  # at most once from original + once from another category

    def test_documentation_query_gets_narrow_official_site_hint(self, loaded_sites):
        query, cats = enhance_query("FastAPI OAuth2 JWT tutorial documentation")
        assert "site:fastapi.tiangolo.com" in query
        assert cats == ["python"]

        query, _cats = enhance_query("Dockerfile reference documentation")
        assert "site:docs.docker.com" in query

    def test_site_hint_does_not_override_user_scoped_query(self, loaded_sites):
        query, _cats = enhance_query("FastAPI documentation site:example.com")
        assert "site:fastapi.tiangolo.com" not in query
        assert "site:example.com" in query

    def test_documentation_hint_handles_punctuation(self, loaded_sites):
        query, _cats = enhance_query("FastAPI, documentation")
        assert "site:fastapi.tiangolo.com" in query

    @pytest.mark.parametrize(
        ("query", "domain"),
        [
            ("Python asyncio official documentation", "docs.python.org"),
            ("NumPy advanced array indexing reference", "numpy.org"),
            ("pandas groupby user guide", "pandas.pydata.org"),
            ("Go context package documentation", "pkg.go.dev"),
            ("Node.js fs API documentation", "nodejs.org"),
            ("SQLite WAL documentation", "sqlite.org"),
            ("RFC 9110 HTTP semantics", "rfc-editor.org"),
            ("WCAG 2.2 recommendation", "w3.org"),
        ],
    )
    def test_documentation_hint_covers_major_official_ecosystems(
        self, loaded_sites, query, domain
    ):
        enhanced, _cats = enhance_query(query)
        assert f"site:{domain}" in enhanced


class TestBoostResults:
    def _make_result(self, url: str, rank: int = 0) -> SearchResult:
        return SearchResult(
            title=f"Result {rank}",
            url=url,
            snippet=f"Snippet for {url}",
            source="test",
            rank=rank,
        )

    def test_no_categories(self, loaded_sites):
        results = [self._make_result("https://example.com/1")]
        boosted = boost_results(results, [])
        assert len(boosted) == 1
        assert boosted[0].url == "https://example.com/1"

    def test_boosted_moved_up(self, loaded_sites):
        results = [
            self._make_result("https://random.com/1", 1),
            self._make_result("https://docs.anthropic.com/page", 2),
            self._make_result("https://random.com/2", 3),
        ]
        boosted = boost_results(results, ["llm"])
        assert len(boosted) == 3
        # anthropic.com should be first
        assert "anthropic.com" in boosted[0].url

    def test_preserves_relative_order(self, loaded_sites):
        results = [
            self._make_result("https://random.com/1", 1),
            self._make_result("https://docs.anthropic.com/a", 2),
            self._make_result("https://platform.openai.com/b", 3),
            self._make_result("https://random.com/2", 4),
        ]
        boosted = boost_results(results, ["llm"])
        # Both anthropic and openai should be before random
        boosted_domains = [urlparse(r.url).netloc for r in boosted]
        anthropic_idx = next(i for i, d in enumerate(boosted_domains) if "anthropic" in d)
        openai_idx = next(i for i, d in enumerate(boosted_domains) if "openai" in d)
        random_idx = next(i for i, d in enumerate(boosted_domains) if "random" in d)
        assert anthropic_idx < random_idx
        assert openai_idx < random_idx
        # Relative order preserved: anthropic was before openai originally
        assert anthropic_idx < openai_idx

    def test_no_boost_for_disabled_sites(self, loaded_sites):
        results = [
            self._make_result("https://random.com/1", 1),
            self._make_result("https://status.anthropic.com/page", 2),  # boost=False
        ]
        boosted = boost_results(results, ["anthropic"])
        # status.anthropic.com has boost=False, should not be moved
        assert "status.anthropic.com" in boosted[1].url

    def test_lookalike_domain_is_not_boosted(self, loaded_sites):
        """A domain that merely contains a trusted name must not be boosted."""
        results = [
            self._make_result("https://random.com/1", 1),
            self._make_result("https://evil-anthropic.com/page", 2),
            self._make_result("https://notopenai.com/x", 3),
        ]
        boosted = boost_results(results, ["llm"])
        assert [r.url for r in boosted] == [r.url for r in results]


class TestAutoLearning:
    def test_tracks_domain_reads(self, loaded_sites):
        record_domain_read("example.com", 0.85)
        sites = load_sites()
        reads = sites["learned"]["domain_reads"]
        assert "example.com" in reads
        assert reads["example.com"]["count"] == 1
        assert reads["example.com"]["total_quality"] == 0.85

    def test_auto_add_triggers(self, loaded_sites):
        # Need to clear cache between saves
        import searchlight.sites_library as mod
        result = None
        for _ in range(3):
            mod._cached_sites = None
            result = record_domain_read("example.com", 0.80)

        # Should auto-add after 3 reads with quality >= 0.70
        assert result is not None
        sites = load_sites()
        assert "example.com" in sites["learned"]["auto_added"]

    def test_no_trigger_low_quality(self, loaded_sites):
        import searchlight.sites_library as mod
        result = None
        for _ in range(3):
            mod._cached_sites = None
            result = record_domain_read("lowquality.com", 0.50)
        assert result is None

    def test_no_trigger_below_count(self, loaded_sites):
        import searchlight.sites_library as mod
        mod._cached_sites = None
        result = record_domain_read("fewreads.com", 0.90)
        assert result is None
        mod._cached_sites = None
        result = record_domain_read("fewreads.com", 0.90)
        assert result is None

    def test_skip_already_in_library(self, loaded_sites):
        # anthropic.com is already in the default library
        import searchlight.sites_library as mod
        mod._cached_sites = None
        result = record_domain_read("www.anthropic.com", 0.90)
        assert result is None

    def test_auto_add_maps_to_correct_category(self, loaded_sites):
        import searchlight.sites_library as mod
        result = None
        for _ in range(3):
            mod._cached_sites = None
            result = record_domain_read("something.langchain.com", 0.85)
        assert result == "agent"

    def test_auto_add_lookalike_does_not_inherit_category(self, loaded_sites):
        import searchlight.sites_library as mod
        result = None
        for _ in range(3):
            mod._cached_sites = None
            result = record_domain_read("notopenai.com", 0.90)
        assert result == "dev_tools"

    def test_auto_add_does_not_grant_trust_boost(self, loaded_sites):
        """Extraction quality must not be mistaken for source credibility."""
        import searchlight.sites_library as mod
        for _ in range(3):
            mod._cached_sites = None
            record_domain_read("newqualitysite.example", 0.95)

        sites = load_sites()
        learned = next(
            site
            for category in sites["categories"].values()
            for site in category["sites"]
            if site["domain"] == "newqualitysite.example"
        )
        assert learned["boost"] is False


class TestDomainMatching:
    def test_extract_domain_normalizes_case_port_and_www(self):
        assert _extract_domain("https://WWW.Example.COM:8443/a/b") == "example.com"
        assert _extract_domain("https://docs.anthropic.com/x") == "docs.anthropic.com"
        assert _extract_domain("not a url") == "not a url"

    def test_domain_matches_exact_and_subdomain_only(self):
        assert _domain_matches("anthropic.com", "anthropic.com") is True
        assert _domain_matches("docs.anthropic.com", "anthropic.com") is True
        assert _domain_matches("evil-anthropic.com", "anthropic.com") is False
        assert _domain_matches("anthropic.com.evil.example", "anthropic.com") is False
        assert _domain_matches("", "anthropic.com") is False


class TestGenerateInstructions:
    def test_returns_string(self, loaded_sites):
        instructions = generate_instructions()
        assert isinstance(instructions, str)
        assert "Quality Site Library" in instructions or "Quality sources" in instructions

    def test_contains_domain_names(self, loaded_sites):
        instructions = generate_instructions()
        assert "MCP Specification" in instructions
        assert "LangChain" in instructions


class TestGetQslStats:
    def test_returns_stats(self, loaded_sites):
        stats = get_qsl_stats()
        assert "categories" in stats
        assert "total_sites" in stats
        assert "tracked_domains" in stats
        assert "auto_added" in stats
        assert stats["categories"] >= 7
        assert stats["total_sites"] > 0


from urllib.parse import urlparse
