"""Unit tests for processing and security modules."""

import pytest

from searchlight.processing.filter import filter_results, deduplicate
from searchlight.processing.truncator import truncate_content
from searchlight.search.base import SearchResult
from searchlight.security.sanitizer import sanitize_query, detect_secrets


class TestFilter:
    def _make_result(self, title="Test", url="https://example.com", snippet="A valid snippet with enough length"):
        return SearchResult(title=title, url=url, snippet=snippet, source="test", rank=1)

    def test_filter_short_snippets(self):
        results = [
            self._make_result(snippet="OK"),
            self._make_result(snippet="This is a long enough snippet to pass the filter"),
        ]
        filtered = filter_results(results, min_snippet_length=20)
        assert len(filtered) == 1

    def test_filter_blocked_domains(self):
        results = [
            self._make_result(url="https://good.com/page", snippet="A good result with enough text content"),
            self._make_result(url="https://spam.com/page", snippet="A spam result with enough text content"),
        ]
        filtered = filter_results(results, blocked_domains=["spam.com"])
        assert len(filtered) == 1

    def test_deduplicate_urls(self):
        results = [
            self._make_result(url="https://example.com/a"),
            self._make_result(url="https://example.com/a"),
            self._make_result(url="https://other.com/b"),
        ]
        deduped = deduplicate(results)
        assert len(deduped) == 2

    def test_deduplicate_same_domain_limit(self):
        results = [
            self._make_result(url="https://example.com/1"),
            self._make_result(url="https://example.com/2"),
            self._make_result(url="https://example.com/3"),
        ]
        deduped = deduplicate(results)
        assert len(deduped) == 2


class TestTruncator:
    def test_no_truncation(self):
        text = "Short text"
        assert truncate_content(text, max_length=100) == text

    def test_truncation_with_annotation(self):
        text = "A" * 10000
        result = truncate_content(text, max_length=5000)
        assert len(result) < len(text)
        assert "Truncated" in result
        assert "% retained" in result


class TestTruncatorMarkdown:
    def test_truncate_markdown_short_text_unchanged(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "# Title\n\nShort content"
        result, meta = truncate_markdown(text, max_length=1000)
        assert result == text
        assert meta["truncated"] is False

    def test_truncate_markdown_at_section_boundary(self):
        from searchlight.processing.truncator import truncate_markdown
        sections = []
        for i in range(1, 11):
            sections.append(f"## Section {i}\n\n" + "X" * 200)
        text = "\n\n".join(sections)
        result, meta = truncate_markdown(text, max_length=1000)
        assert meta["truncated"] is True
        assert meta["sections_total"] == 10
        assert meta["sections_retained"] < 10
        assert "## Section" in result

    def test_truncate_markdown_no_headings_fallback(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "\n\n".join("Paragraph " + str(i) + " " + "A" * 200 for i in range(10))
        result, meta = truncate_markdown(text, max_length=800)
        assert meta["truncated"] is True
        assert len(result) <= 900

    def test_truncate_markdown_single_long_section(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "## Only Section\n\n" + "A" * 5000
        result, meta = truncate_markdown(text, max_length=1000)
        assert meta["truncated"] is True
        assert len(result) < 1500

    def test_truncate_markdown_preserves_code_blocks(self):
        from searchlight.processing.truncator import truncate_markdown
        text = "## Code\n\n```\ndef hello():\n    print('hi')\n```\n\n## Next\n\n" + "B" * 2000
        result, meta = truncate_markdown(text, max_length=500)
        assert "```" not in result or result.count("```") % 2 == 0


class TestSanitizer:
    def test_sanitize_github_token(self):
        query = "error with ghp_abcdefghijklmnopqrstuvwxyz1234567890abcde"
        result, _ = sanitize_query(query)
        assert "ghp_" not in result
        assert "[REDACTED_GITHUB_TOKEN]" in result

    def test_sanitize_aws_key(self):
        query = "how to use AKIAIOSFODNN7EXAMPLE key"
        result, _ = sanitize_query(query)
        assert "AKIA" not in result

    def test_clean_query_unchanged(self):
        query = "Python asyncio tutorial"
        result, truncated = sanitize_query(query)
        assert result == query
        assert truncated is False

    def test_query_length_truncation(self):
        query = "a" * 600
        result, truncated = sanitize_query(query)
        assert len(result) == 500
        assert truncated is True

    def test_detect_secrets(self):
        query = "error with ghp_abcdefghijklmnopqrstuvwxyz1234567890abcde"
        secrets = detect_secrets(query)
        assert len(secrets) >= 1


class TestClassifySource:
    """Tests for source type classification (R5)."""

    def test_github(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://github.com/user/repo") == "GitHub"

    def test_youtube(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://youtube.com/watch?v=abc") == "Video"

    def test_stackoverflow(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://stackoverflow.com/questions/123") == "Q&A"

    def test_official_docs(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://docs.python.org/3/library/asyncio.html") == "Official"

    def test_docs(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://docs.example.com/guide") == "Docs"

    def test_blog(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://medium.com/@user/article") == "Blog"

    def test_web_default(self):
        from searchlight.server import _classify_source
        assert _classify_source("https://example.com/page") == "Web"
