"""HTTP fetcher — lightweight web page fetching with SSL progressive degradation."""

from __future__ import annotations

import logging
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urlparse

import certifi
import httpx

logger = logging.getLogger("searchlight.reader.fetcher")

DEFAULT_TIMEOUT = 15.0
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

FETCH_HEADERS = {
    "User-Agent": DEFAULT_USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}


@dataclass
class FetchedPage:
    url: str
    status_code: int
    content_type: str
    html: str
    encoding: str = "utf-8"
    elapsed_ms: int = 0

    @property
    def is_success(self) -> bool:
        return 200 <= self.status_code < 300

    @property
    def is_html(self) -> bool:
        return "text/html" in self.content_type


async def fetch_page(url: str, timeout: float = DEFAULT_TIMEOUT) -> FetchedPage:
    """Fetch a web page with SSL progressive degradation.

    Primary: certifi CA bundle (comprehensive intermediate certs).
    Fallback: verify=False only on ssl.SSLCertVerificationError.
    """
    try:
        return await _do_fetch(url, timeout, verify=certifi.where())
    except ssl.SSLCertVerificationError:
        logger.warning(f"SSL verification failed for {url}, retrying without verification")
        return await _do_fetch(url, timeout, verify=False)


async def _do_fetch(url: str, timeout: float, verify) -> FetchedPage:
    """Internal fetch with configurable SSL verification."""
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=True,
        timeout=timeout,
        verify=verify,
        headers=FETCH_HEADERS,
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


def is_valid_url(url: str) -> bool:
    """Check if a URL is valid HTTP/HTTPS."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False
