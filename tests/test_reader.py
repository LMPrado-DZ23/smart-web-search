"""Unit tests for reader modules."""


import pytest

from searchlight.reader.extractor import extract_content
from searchlight.reader.fetcher import FetchedPage, is_onion_url, is_safe_public_url, is_valid_url


class TestFetcher:
    def test_valid_urls(self):
        assert is_valid_url("https://example.com") is True
        assert is_valid_url("http://docs.python.org/3/library/") is True
        assert is_valid_url("ftp://files.example.com") is False
        assert is_valid_url("not-a-url") is False
        assert is_valid_url("") is False

    def test_onion_requires_explicit_opt_in(self):
        onion = "http://exampleexampleexampleexampleexampleexampleexampleexample.onion"
        assert is_onion_url(onion) is True
        assert is_safe_public_url(onion) is False
        assert is_safe_public_url(onion, allow_onion=True) is True

    def test_private_destinations_are_blocked(self):
        assert is_safe_public_url("http://127.0.0.1:8080") is False
        assert is_safe_public_url("http://169.254.169.254/latest/meta-data") is False
        assert is_safe_public_url("http://localhost/admin") is False
        assert is_safe_public_url("https://example.com") is True

    def test_adversarial_schemes_are_rejected(self):
        for url in (
            "file:///etc/passwd",
            "javascript:alert(1)",
            "data:text/html,<b>x</b>",
            "ftp://example.com/x",
        ):
            assert is_safe_public_url(url) is False

    def test_userinfo_cannot_smuggle_a_metadata_address(self):
        assert is_safe_public_url("https://example.com@169.254.169.254/") is False
        assert is_safe_public_url("https://169.254.169.254@example.com/") is True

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


class TestExtractorMarkdown:
    def test_trafilatura_produces_markdown(self):
        html = """
        <html><body><article>
        <h1>Title</h1>
        <h2>Section 1</h2>
        <p>Hello <strong>world</strong>. This is a test article with enough content to pass trafilatura extraction threshold.</p>
        <h2>Section 2</h2>
        <ul><li>item 1</li><li>item 2</li></ul>
        <p>Additional paragraph to ensure we have more than one hundred characters in this document for proper extraction.</p>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert result.method == "trafilatura"
        assert "**" in result.text or "##" in result.text

    def test_markdown_output_has_headings(self):
        html = """
        <html><body><article>
        <h1>Main Title</h1>
        <h2>First Section</h2>
        <p>Content paragraph with enough text for trafilatura extraction to work properly.</p>
        <h2>Second Section</h2>
        <p>More content in the second section of this test article document.</p>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert "##" in result.text or "**" in result.text

    def test_quality_report_attached(self):
        html = """
        <html><body><article>
        <h1>Title</h1>
        <p>Content with enough length to pass quality checks and score above zero.</p>
        </article></body></html>
        """
        result = extract_content(html, url="https://example.com")
        assert result.success is True
        assert result.quality_report is not None
        assert result.quality_report.overall > 0


class TestQualityReport:
    def test_empty_text(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("")
        assert report.overall == 0.0
        assert report.is_js_rendered is False

    def test_long_structured_markdown(self):
        from searchlight.reader.extractor import _assess_quality
        text = "# Title\n\n## Section 1\n\n" + "A" * 300 + "\n\n## Section 2\n\n" + "B" * 300 + "\n\n- item 1\n- item 2"
        report = _assess_quality(text)
        assert report.overall > 0.6
        assert report.density > 0.5
        assert report.structure > 0.3
        assert report.complete > 0.5

    def test_html_residue_penalty(self):
        from searchlight.reader.extractor import _assess_quality
        text = "Good text" + "<div>" * 10
        report = _assess_quality(text)
        assert report.html_clean < 0.5

    def test_noisy_text_penalty(self):
        from searchlight.reader.extractor import _assess_quality
        text = "cookie consent gdpr subscribe newsletter navigation menu accept privacy policy " * 20
        report = _assess_quality(text)
        assert report.noise_free < 0.5

    def test_js_rendered_detection(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Loading...", html='<html><body><div id="__NEXT_DATA__">')
        assert report.is_js_rendered is True

    def test_quality_report_to_str(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Some decent text here with enough content to score above zero.")
        s = str(report)
        assert "%" in s
        assert "density:" in s

    def test_short_text_scores_low(self):
        from searchlight.reader.extractor import _assess_quality
        report = _assess_quality("Hi")
        assert report.overall < 0.5


class TestSSLRetry:
    @pytest.mark.asyncio
    async def test_fetch_refuses_insecure_fallback_by_default(self, monkeypatch):
        """An SSL failure must surface unless the operator opts into insecure TLS."""
        import ssl
        from unittest.mock import patch

        from searchlight.reader import fetcher as module

        monkeypatch.delenv("SEARCHLIGHT_ALLOW_INSECURE_TLS", raising=False)
        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        verifies = []

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            verifies.append(verify)
            raise ssl.SSLCertVerificationError(0, "certificate verify failed")

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page

            with pytest.raises(ssl.SSLCertVerificationError):
                await fetch_page("https://example.com")

        assert len(verifies) == 1
        assert verifies[0] is not False

    @pytest.mark.asyncio
    async def test_fetch_insecure_fallback_when_opted_in(self, monkeypatch):
        """The explicit opt-in retries without verification and marks the page."""
        import ssl
        from unittest.mock import patch

        from searchlight.reader import fetcher as module

        monkeypatch.setenv("SEARCHLIGHT_ALLOW_INSECURE_TLS", "true")
        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        call_count = 0

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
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
        assert result.tls_verified is False
        assert call_count == 2

    @pytest.mark.asyncio
    async def test_fetch_no_retry_on_non_ssl_error(self, monkeypatch):
        """Should NOT retry on non-SSL connection errors."""
        from unittest.mock import patch

        import httpx

        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            raise httpx.ConnectError("DNS resolution failed")

        with patch("searchlight.reader.fetcher._do_fetch", side_effect=mock_do_fetch):
            from searchlight.reader.fetcher import fetch_page
            with pytest.raises(httpx.ConnectError):
                await fetch_page("https://nonexistent.example.com")


class TestSsrfAndRedirects:
    """SSRF validation must cover both the initial host and every redirect hop."""

    @staticmethod
    def _page(url: str, status: int = 200, location: str = ""):
        from searchlight.reader.fetcher import FetchedPage

        return FetchedPage(
            url=url,
            status_code=status,
            content_type="text/html",
            html="<html>ok</html>",
            elapsed_ms=1,
            location=location,
        )

    def test_ipv4_mapped_ipv6_private_address_is_blocked(self):
        from searchlight.reader.fetcher import _is_blocked_address

        assert _is_blocked_address("::ffff:127.0.0.1") is True
        assert _is_blocked_address("93.184.216.34") is False

    @pytest.mark.asyncio
    async def test_hostname_resolving_to_private_address_is_rejected(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("10.1.2.3",)
        )

        async def forbidden(*args, **kwargs):
            raise AssertionError("network fetch must not run for a blocked host")

        monkeypatch.setattr(module, "_do_fetch", forbidden)

        with pytest.raises(ValueError, match="non-public address"):
            await module.fetch_page("https://looks-public.example")

    @pytest.mark.asyncio
    async def test_hostname_with_public_address_is_fetched(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            return self._page(url)

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)
        page = await module.fetch_page("https://public.example")

        assert page.status_code == 200

    def test_pinned_request_builds_ip_url_with_host_and_sni(self):
        from searchlight.reader.fetcher import _pinned_request

        target, host_header, sni = _pinned_request("https://example.com/a?b=1", "93.184.216.34")
        assert target == "https://93.184.216.34/a?b=1"
        assert host_header == "example.com"
        assert sni == "example.com"

        target6, host6, _ = _pinned_request("https://example.com:8443/a", "2606:4700::1")
        assert target6 == "https://[2606:4700::1]:8443/a"
        assert host6 == "example.com:8443"

    @pytest.mark.asyncio
    async def test_hostname_fetch_pins_validated_address(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        seen: dict[str, object] = {}

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            seen.update(kwargs)
            return self._page(url)

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)
        page = await module.fetch_page("https://public.example")

        assert seen.get("pin") == "93.184.216.34"
        assert page.status_code == 200

    @pytest.mark.asyncio
    async def test_proxy_fetch_does_not_pin(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        seen: dict[str, object] = {}

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            seen.update(kwargs)
            seen["proxy"] = proxy
            return self._page(url)

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)
        page = await module.fetch_page(
            "https://public.example", proxy="socks5://127.0.0.1:9050"
        )

        assert seen.get("pin") is None
        assert seen.get("proxy") == "socks5://127.0.0.1:9050"
        assert page.resolved_ip == ""

    @pytest.mark.asyncio
    async def test_redirect_to_private_address_is_rejected(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        calls: list[str] = []

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            calls.append(url)
            return self._page(url, status=302, location="http://169.254.169.254/latest/meta-data/")

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)

        with pytest.raises(ValueError, match="non-public"):
            await module.fetch_page("https://public.example")

        assert calls == ["https://public.example"]

    @pytest.mark.asyncio
    async def test_redirect_to_non_http_scheme_is_rejected(self, monkeypatch):
        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            return self._page(url, status=302, location="file:///etc/passwd")

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)

        with pytest.raises(ValueError, match="non-public"):
            await module.fetch_page("https://public.example")

    @pytest.mark.asyncio
    async def test_redirect_to_public_host_is_followed_and_revalidated(self, monkeypatch):
        from searchlight.reader import fetcher as module

        resolved: list[str] = []

        def resolver(host, port=None):
            resolved.append(host)
            return ("93.184.216.34",)

        monkeypatch.setattr(module, "resolve_host_addresses", resolver)

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            if url == "https://public.example":
                return self._page(url, status=301, location="/next")
            return self._page(url)

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)
        page = await module.fetch_page("https://public.example")

        assert page.status_code == 200
        assert page.url == "https://public.example/next"
        assert resolved.count("public.example") == 2

    @pytest.mark.asyncio
    async def test_redirect_loop_is_capped(self, monkeypatch):
        import httpx

        from searchlight.reader import fetcher as module

        monkeypatch.setattr(
            module, "resolve_host_addresses", lambda host, port=None: ("93.184.216.34",)
        )
        count = 0

        async def mock_do_fetch(url, timeout, verify, proxy=None, **kwargs):
            nonlocal count
            count += 1
            return self._page(url, status=302, location="/loop")

        monkeypatch.setattr(module, "_do_fetch", mock_do_fetch)

        with pytest.raises(httpx.TooManyRedirects):
            await module.fetch_page("https://public.example")

        assert count == module.MAX_REDIRECTS + 1


class TestExtractPreview:
    def test_preview_extracts_headings_and_first_paragraphs(self):
        from searchlight.reader.extractor import extract_preview
        markdown = "# Page Title\n\n## Introduction\n\nFirst para of intro.\n\nSecond para of intro.\n\n## Architecture\n\nFirst para of architecture.\n\n## Conclusion\n\n" + "X" * 500
        preview = extract_preview(markdown, max_chars=800)
        assert "# Page Title" in preview
        assert "## Introduction" in preview
        assert "First para of intro" in preview
        assert "Second para of intro" not in preview
        assert "## Architecture" in preview

    def test_preview_no_headings(self):
        from searchlight.reader.extractor import extract_preview
        text = "Just plain text without any headings at all. " * 50
        preview = extract_preview(text, max_chars=500)
        assert len(preview) <= 600

    def test_preview_respects_max_chars(self):
        from searchlight.reader.extractor import extract_preview
        sections = [f"## Section {i}\n\n" + "A" * 200 for i in range(20)]
        text = "# Title\n\n" + "\n\n".join(sections)
        preview = extract_preview(text, max_chars=500)
        assert len(preview) <= 700
