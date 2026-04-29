"""Unit tests for reader modules."""

import pytest
from unittest.mock import AsyncMock, MagicMock

from searchlight.reader.fetcher import is_valid_url, FetchedPage
from searchlight.reader.extractor import extract_content, _quality_score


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
        assert result.quality_score > 0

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
        assert result.quality_score >= 0

    def test_extract_empty_html(self):
        result = extract_content("", url="https://example.com")
        assert result.success is False
        assert result.quality_score == 0.0


class TestQualityScore:
    def test_empty_text(self):
        assert _quality_score("") == 0.0

    def test_short_text(self):
        score = _quality_score("Hello")
        assert 0.0 <= score <= 1.0

    def test_long_structured_text(self):
        text = "A" * 300 + "\n\n" + "B" * 300
        score = _quality_score(text)
        assert score > 0.5

    def test_html_residue_penalty(self):
        text = "Good text" + "<div>" * 10
        score = _quality_score(text)
        assert score < 0.5


class TestSSLRetry:
    @pytest.mark.asyncio
    async def test_fetch_ssl_fallback_on_verification_error(self):
        """Should retry with verify=False on SSLCertVerificationError."""
        from unittest.mock import patch, AsyncMock
        import ssl

        call_count = 0

        async def mock_do_fetch(url, timeout, verify):
            nonlocal call_count
            call_count += 1
            if call_count == 1 and verify is not False:
                raise ssl.SSLCertVerificationError(0, "certificate verify failed")
            from searchlight.reader.fetcher import FetchedPage
            return FetchedPage(
                url=url, status_code=200, content_type="text/html",
                html="<html>ok</html>", elapsed_ms=100
            )

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page
            result = await fetch_page("https://example.com")
            assert result.status_code == 200
            assert call_count == 2

    @pytest.mark.asyncio
    async def test_fetch_no_retry_on_non_ssl_error(self):
        """Should NOT retry on non-SSL connection errors."""
        from unittest.mock import patch
        import httpx

        async def mock_do_fetch(url, timeout, verify):
            raise httpx.ConnectError("DNS resolution failed")

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page
            with pytest.raises(httpx.ConnectError):
                await fetch_page("https://nonexistent.example.com")
