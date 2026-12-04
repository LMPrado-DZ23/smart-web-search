"""HTTP fetcher — lightweight web page fetching with SSL progressive degradation."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import socket
import ssl
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import certifi
import httpx

from searchlight.access.config import AccessBudget, AccessConfig, build_access_config
from searchlight.access.detector import detect
from searchlight.access.metrics import access_metrics
from searchlight.access.verdict import AccessBlockedError, AccessVerdict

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
    location: str = ""
    resolved_ip: str = ""
    access: AccessVerdict | None = None
    blocked: bool = False
    tier: str = "T0"
    access_reason: str = ""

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

    This synchronous check blocks non-HTTP(S) schemes, local hostnames and
    private/loopback/link-local/reserved IP literals. Hostnames still need the
    resolved-address check performed by :func:`_validate_target`; `.onion`
    targets are only allowed with the explicit opt-in.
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


REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
MAX_REDIRECTS = 5


def resolve_host_addresses(host: str, port: int | None = None) -> tuple[str, ...]:
    """Resolve *host* to its IP addresses for SSRF validation.

    Module-level and synchronous so tests can inject a deterministic resolver
    without touching the network.
    """
    infos = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    addresses: list[str] = []
    for info in infos:
        address = info[4][0]
        if address not in addresses:
            addresses.append(address)
    return tuple(addresses)


def _is_blocked_address(value: str) -> bool:
    """Return True when a resolved address is not a public unicast destination."""
    try:
        address = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return True
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
        or address.is_multicast
    )


async def _validate_target(url: str, *, allow_onion: bool) -> str | None:
    """Reject non-public targets and return the validated address to pin.

    Returns ``None`` when no pinning is possible or needed (`.onion` targets and
    IP literals); otherwise returns the first validated address so the caller can
    connect to exactly the address that was checked.
    """
    if not is_safe_public_url(url, allow_onion=allow_onion):
        raise ValueError("Refusing non-public or non-HTTP(S) URL")
    if is_onion_url(url):
        return None
    parsed = urlparse(url)
    host = (parsed.hostname or "").rstrip(".")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        return None  # IP literal already checked by is_safe_public_url
    addresses = await asyncio.to_thread(resolve_host_addresses, host, parsed.port)
    if not addresses:
        raise ValueError(f"Refusing unresolved host: {host}")
    if any(_is_blocked_address(address) for address in addresses):
        raise ValueError(f"Refusing host that resolves to a non-public address: {host}")
    return addresses[0]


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


def _pinned_request(url: str, pin: str) -> tuple[str, str, str]:
    """Return (URL using the validated IP, Host header, TLS SNI hostname)."""
    parsed = urlparse(url)
    host = parsed.hostname or ""
    port = parsed.port
    default_port = 443 if parsed.scheme == "https" else 80
    netloc = f"[{pin}]" if ":" in pin else pin
    if port and port != default_port:
        netloc = f"{netloc}:{port}"
        host_header = f"{host}:{port}"
    else:
        host_header = host
    return parsed._replace(netloc=netloc).geturl(), host_header, host


async def _retry_without_verification(
    url: str,
    timeout: float,
    proxy: str | None,
    cause: BaseException,
    *,
    pin: str | None = None,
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
    page = await _do_fetch(url, timeout, verify=False, proxy=proxy, pin=pin)
    page.tls_verified = False
    return page


async def _fetch_once(
    url: str,
    timeout: float,
    *,
    proxy: str | None,
    pin: str | None = None,
) -> FetchedPage:
    """Perform a single request, applying the documented TLS fallback policy."""
    try:
        return await _do_fetch(url, timeout, verify=certifi.where(), proxy=proxy, pin=pin)
    except (ssl.SSLCertVerificationError, ssl.SSLError) as exc:
        return await _retry_without_verification(url, timeout, proxy, exc, pin=pin)
    except httpx.ConnectError as exc:
        if not _is_ssl_error(exc):
            raise
        return await _retry_without_verification(url, timeout, proxy, exc, pin=pin)


async def fetch_page(
    url: str,
    timeout: float = DEFAULT_TIMEOUT,
    *,
    proxy: str | None = None,
    allow_onion: bool = False,
    access: AccessConfig | None = None,
) -> FetchedPage:
    """Fetch a web page with verified TLS and per-hop SSRF validation.

    Every hostname — the initial target and each redirect — is resolved and
    rejected when any address is private, loopback, link-local, reserved,
    multicast or unspecified. Redirects are followed manually so no hop can skip
    that check. An SSL verification failure is surfaced unless
    ``SEARCHLIGHT_ALLOW_INSECURE_TLS=true`` is explicitly set, and the returned
    page then records ``tls_verified=False``.
    """
    policy = access or build_access_config()
    budget = AccessBudget(policy.budget_seconds)
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        if budget.expired:
            raise TimeoutError("Access budget exhausted before fetch")
        if is_onion_url(current) and not proxy:
            raise ValueError("Onion URLs require an explicit Tor proxy")
        pin = await asyncio.wait_for(
            _validate_target(current, allow_onion=allow_onion),
            timeout=budget.timeout_for(timeout),
        )
        # A proxy resolves the destination itself, so an IP pin cannot apply.
        page = await _fetch_once(
            current,
            budget.timeout_for(timeout),
            proxy=proxy,
            pin=None if proxy else pin,
        )
        if page.blocked and policy.mode == "strict" and page.access:
            raise AccessBlockedError(current, page.access, "T0")
        if page.status_code not in REDIRECT_STATUSES or not page.location:
            return page
        current = urljoin(current, page.location)
    raise httpx.TooManyRedirects(f"Exceeded {MAX_REDIRECTS} redirects")


async def _do_fetch(
    url: str,
    timeout: float,
    verify,
    proxy: str | None = None,
    *,
    pin: str | None = None,
) -> FetchedPage:
    """Internal single request, optionally pinned to a validated IP address.

    When ``pin`` is set the connection targets that IP while the ``Host`` header
    and TLS ``sni_hostname`` keep the original hostname, so certificate and
    virtual-host checks still apply to the name the operator asked for.
    """
    target = url
    request_headers: dict[str, str] | None = None
    extensions: dict[str, str] | None = None
    if pin and not proxy:
        target, host_header, sni_hostname = _pinned_request(url, pin)
        request_headers = {"Host": host_header}
        extensions = {"sni_hostname": sni_hostname}
    start = time.monotonic()
    async with httpx.AsyncClient(
        follow_redirects=False,
        timeout=timeout,
        verify=verify,
        headers=FETCH_HEADERS,
        proxy=proxy,
    ) as client:
        response = await client.get(target, headers=request_headers, extensions=extensions)
    elapsed = int((time.monotonic() - start) * 1000)

    content_type = response.headers.get("content-type", "text/html")
    encoding = response.encoding or "utf-8"

    page = FetchedPage(
        url=url,
        status_code=response.status_code,
        content_type=content_type,
        html=response.text,
        encoding=encoding,
        elapsed_ms=elapsed,
        location=response.headers.get("location", ""),
        resolved_ip=pin or "",
    )
    page.access = detect(page.html, page.status_code, page.url, response.headers)
    access_metrics.record(page.access)
    page.blocked = page.access.blocked
    page.access_reason = "; ".join(page.access.reasons)
    return page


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

    page = FetchedPage(
        url=url,
        status_code=response.status_code,
        content_type="text/markdown",
        html=response.text,
        encoding="utf-8",
        elapsed_ms=elapsed,
    )
    page.access = detect(page.html, page.status_code, page.url, response.headers)
    access_metrics.record(page.access)
    page.blocked = page.access.blocked
    page.access_reason = "; ".join(page.access.reasons)
    return page


def is_valid_url(url: str) -> bool:
    """Check if a URL is valid HTTP/HTTPS."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False
