"""HTTP fetcher — lightweight web page fetching with SSL progressive degradation."""

from __future__ import annotations

import ipaddress
import logging
import os
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import certifi
import httpx

logger = logging.getLogger("searchlight.reader.fetcher")

DEFAULT_TIMEOUT = 15.0
JINA_TIMEOUT = 15.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

FETCH_HEADERS = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

JINA_HEADERS = {
    "Accept": "text/markdown",
}


@dataclass
class FetchedPage:
    url: str
    status_code: int
    content_type: str
    html: str
    encoding: str = "utf-8"
    elapsed_ms: int = 0
    tls_verified: bool = True

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


def _is_ssl_error(exc: BaseException) -> bool:
    """Check if an exception is SSL-related, including httpx-wrapped variants."""
    if isinstance(exc, ssl.SSLCertVerificationError):
        return True
    if isinstance(exc, ssl.SSLError):
        return True
    # httpx wraps SSL errors in ConnectError with __cause__ chain
    cause = exc.__cause__
    while cause is not None:
        if isinstance(cause, (ssl.SSLCertVerificationError, ssl.SSLError)):
            return True
        cause = cause.__cause__
    return False


def is_onion_url(url: str) -> bool:
    """Return whether *url* targets a v3-style public Tor hostname."""
    try:
        parsed = urlparse(url)
        hostname = (parsed.hostname or "").lower().rstrip(".")
        return parsed.scheme in ("http", "https") and hostname.endswith(".onion")
    except Exception:
        return False


def is_safe_public_url(url: str, *, allow_onion: bool = False) -> bool:
    """Validate a fetch target without allowing obvious SSRF destinations.

    DNS resolution is intentionally left to the configured HTTP transport. This
    check blocks local/private IP literals and local hostnames, while allowing
    public HTTP(S) URLs and opt-in `.onion` URLs.
    """
    try:
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        hostname = parsed.hostname.lower().rstrip(".")
        if is_onion_url(url):
            return allow_onion
        if hostname in {"localhost", "localhost.localdomain"} or hostname.endswith(".localhost"):
            return False
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            return True
        return not (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_reserved
            or address.is_unspecified
        )
    except ValueError:
        return False


ALLOW_INSECURE_TLS_ENV = "SEARCHLIGHT_ALLOW_INSECURE_TLS"


def insecure_tls_allowed() -> bool:
    """Return whether the operator explicitly opted into unverified TLS."""
    return os.environ.get(ALLOW_INSECURE_TLS_ENV, "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _host_label(url: str) -> str:
    return urlparse(url).hostname or "<unknown>"


async def _retry_without_verification(
    url: str,
    timeout: float,
    proxy: str | None,
    cause: BaseException,
) -> FetchedPage:
    host = _host_label(url)
    if not insecure_tls_allowed():
        logger.warning(
            "TLS verification failed for %s; refusing insecure fallback "
            "(set %s=true to opt in)",
            host,
            ALLOW_INSECURE_TLS_ENV,
        )
        raise cause
    logger.warning(
        "TLS verification failed for %s; retrying without verification because %s=true",
        host,
        ALLOW_INSECURE_TLS_ENV,
    )
    page = await _do_fetch(url, timeout, verify=False, proxy=proxy)
    page.tls_verified = False
    return page


async def fetch_page(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    *,
    proxy: str | None = None,
    allow_onion: bool = False,
) -> FetchedPage:
    """Fetch a web page with verified TLS by default.

    Primary: certifi CA bundle (comprehensive intermediate certs). An SSL
    verification failure is surfaced as an error; the insecure fallback runs
    only when ``SEARCHLIGHT_ALLOW_INSECURE_TLS=true`` is explicitly set, and the
    returned page then records ``tls_verified=False``.
    """
    if not is_safe_public_url(url, allow_onion=allow_onion):
        raise ValueError("Refusing non-public or non-HTTP(S) URL")
    if is_onion_url(url) and not proxy:
        raise ValueError("Onion URLs require an explicit Tor proxy")
    try:
        return await _do_fetch(url, timeout, verify=certifi.where(), proxy=proxy)
    except (ssl.SSLCertVerificationError, ssl.SSLError) as exc:
        return await _retry_without_verification(url, timeout, proxy, exc)
    except httpx.ConnectError as exc:
        if not _is_ssl_error(exc):
            raise
        return await _retry_without_verification(url, timeout, proxy, exc)


async def _do_fetch(url: str, timeout: float, verify, proxy: str | None = None) -> FetchedPage:
    """Internal fetch with configurable SSL verification."""
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        verify=verify,
        headers=FETCH_HEADERS,
        proxy=proxy,
    ) as client:
        response = await client.get(url)
    elapsed = int((time.monotonic() - start) * 1000)

    content_type = response.headers.get("content-type", "text/html")
    encoding = response.encoding or "utf-8"

    return FetchedPage(
        url=str(response.url),
        status_code=response.status_code,
        content_type=content_type,
        html=response.text,
        encoding=encoding,
        elapsed_ms=elapsed,
    )


async def fetch_via_jina(url: str, timeout: float = JINA_TIMEOUT) -> FetchedPage:
    """Fetch a page via Jina AI Reader proxy for JS-rendered pages.

    Uses r.jina.ai to render JavaScript and return clean Markdown.
    Free, no API key required.
    """
    jina_url = f"https://r.jina.ai/{url}"
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        headers=JINA_HEADERS,
    ) as client:
        response = await client.get(jina_url)
    elapsed = int((time.monotonic() - start) * 1000)

    return FetchedPage(
        url=url,
        status_code=response.status_code,
        content_type="text/markdown",
        html=response.text,
        encoding="utf-8",
        elapsed_ms=elapsed,
    )


def is_valid_url(url: str) -> bool:
    """Check if a URL is valid HTTP/HTTPS."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False
