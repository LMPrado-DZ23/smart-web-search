"""Unit tests for processing and security modules."""

import pytest

from searchlight.processing.filter import filter_results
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
        assert "long enough" in filtered[0].snippet

    def test_filter_blocked_domains(self):
        results = [
            self._make_result(url="https://good.com/page", snippet="A good result with enough text content"),
            self._make_result(url="https://spam.com/page", snippet="A spam result with enough text content"),
        ]
        filtered = filter_results(results, blocked_domains=["spam.com"])
        assert len(filtered) == 1
        assert "good.com" in filtered[0].url


class TestTruncator:
    def test_no_truncation(self):
        text = "Short text"
        assert truncate_content(text, max_length=100) == text

    def test_truncation_with_paragraph_break(self):
        text = "A" * 5000 + "\n\n" + "B" * 5000
        result = truncate_content(text, max_length=6000)
        assert len(result) < len(text)
        assert "truncated" in result

    def test_truncation_exact_limit(self):
        text = "A" * 10000
        result = truncate_content(text, max_length=5000)
        assert len(result) < len(text)


class TestSanitizer:
    def test_sanitize_github_token(self):
        query = "error with ghp_abcdefghijklmnopqrstuvwxyz1234567890"
        result = sanitize_query(query)
        assert "ghp_" not in result
        assert "[REDACTED_GITHUB_TOKEN]" in result

    def test_sanitize_aws_key(self):
        query = "how to use AKIAIOSFODNN7EXAMPLE key"
        result = sanitize_query(query)
        assert "AKIA" not in result
        assert "[REDACTED_AWS_KEY]" in result

    def test_sanitize_openai_key(self):
        query = "sk-1234567890abcdef1234567890abcdef1234567890abcdef1234"
        result = sanitize_query(query)
        assert "sk-" not in result

    def test_clean_query_unchanged(self):
        query = "Python asyncio tutorial"
        result = sanitize_query(query)
        assert result == query

    def test_detect_secrets(self):
        query = "error with ghp_abcdefghijklmnopqrstuvwxyz1234567890 and AKIAIOSFODNN7EXAMPLE"
        secrets = detect_secrets(query)
        assert len(secrets) >= 1
