"""Unit tests for reader modules."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from searchlight.reader.fetcher import is_valid_url, FetchedPage
from searchlight.reader.extractor import extract_content


class TestFetcher:
    def test_valid_urls(self):
        assert is_valid_url("https://example.com") is True
        assert is_valid_url("http://docs.python.org/3/library/") is True
        assert is_valid_url("ftp://files.example.com") is False
        assert is_valid_url("not-a-url") is False
        assert is_valid_url("") is False

    def test_fetched_page_properties(self):
        page = FetchedPage(url="https://example.com", status_code=200, content_type="text/html", html="<p>hi</p>")
        assert page.is_success is True
        assert page.is_html is True

    def test_fetched_page_error(self):
        page = FetchedPage(url="https://example.com", status_code=404, content_type="text/html", html="")
        assert page.is_success is False


class TestExtractor:
    def test_extract_from_article(self):
        html = """
        <html>
        <head><title>Test Article</title></head>
        <body>
            <article>
                <h1>Test Article</h1>
                <p>This is a test article with enough content to be extracted by trafilatura.
                It contains multiple sentences about important technical topics.</p>
                <p>The second paragraph provides additional context and detail about the subject
                matter being discussed in this test document.</p>
            </article>
        </body>
        </html>
        """
        result = extract_content(html, url="https://example.com/article")
        assert result.success is True
        assert len(result.text) > 50

    def test_extract_fallback_to_bs4(self):
        html = """
        <html>
        <head><title>Simple Page</title></head>
        <body>
            <p>Simple paragraph with some text content for testing purposes.</p>
            <p>Another paragraph to ensure enough content is present.</p>
        </body>
        </html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert "Simple paragraph" in result.text or len(result.text) > 20

    def test_extract_empty_html(self):
        result = extract_content("", url="https://example.com")
        assert result.success is False
