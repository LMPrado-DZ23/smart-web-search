"""Deterministic, conservative access-control classifier."""

from __future__ import annotations

import re
from collections.abc import Mapping
from urllib.parse import urlparse

from searchlight.access.verdict import AccessKind, AccessVerdict

STATUS_WEIGHT = {403: 0.20, 429: 0.30, 503: 0.25}
HOST_HINTS = {
    "challenges.cloudflare.com": AccessKind.CLOUDFLARE,
    "wappass.baidu.com": AccessKind.BAIDU_WAPPASS,
    "captcha-delivery.com": AccessKind.ARKOSE,
    "px-cdn.net": AccessKind.PERIMETERX,
    "datadome.co": AccessKind.DATADOME,
}
HEADER_HINTS = {
    "cf-mitigated": AccessKind.CLOUDFLARE,
    "x-datadome": AccessKind.DATADOME,
    "x-px-block": AccessKind.PERIMETERX,
}

_PATTERNS: tuple[tuple[AccessKind, tuple[str, ...], float], ...] = (
    (AccessKind.TURNSTILE, ("cf-turnstile", "challenges.cloudflare.com/turnstile"), 0.55),
    (AccessKind.RECAPTCHA, ("g-recaptcha", "www.google.com/recaptcha"), 0.55),
    (AccessKind.HCAPTCHA, ("h-captcha", "js.hcaptcha.com/1/api.js"), 0.55),
    (AccessKind.ARKOSE, ("arkose", "funcaptcha"), 0.55),
    (AccessKind.ALTCHA, ("altcha",), 0.55),
    (AccessKind.CLOUDFLARE, ("cf-chl-", "cloudflare ray id", "just a moment"), 0.55),
    (AccessKind.DATADOME, ("datadome",), 0.55),
    (AccessKind.PERIMETERX, ("perimeterx", "px-captcha"), 0.55),
    (AccessKind.AWS_WAF, ("awswaf", "aws waf"), 0.55),
    (AccessKind.BAIDU_WAPPASS, ("wappass",), 0.55),
    (AccessKind.DDG_ANOMALY, ("unusual traffic from your computer network", "ddg anomaly"), 0.55),
    (AccessKind.PAYWALL, ("subscribe to continue", "subscription required"), 0.70),
    (AccessKind.LOGIN_WALL, ("sign in to continue", "log in to continue", "login required"), 0.70),
    (AccessKind.GEOBLOCK, ("not available in your country", "unavailable in your region"), 0.70),
    (AccessKind.JS_REQUIRED, ("enable javascript to continue", "javascript is required"), 0.70),
    (AccessKind.RATE_LIMIT, ("too many requests", "rate limit exceeded", "temporarily blocked"), 0.70),
)


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", value or "").strip().lower()


def detect(
    html: str,
    status: int,
    final_url: str = "",
    headers: Mapping[str, str] | None = None,
) -> AccessVerdict:
    """Classify access controls without fetching, solving, or recovering."""
    body = _clean(html)
    normalized_headers = {_clean(k): _clean(v) for k, v in (headers or {}).items()}
    scores: dict[AccessKind, float] = {}
    reasons: dict[AccessKind, list[str]] = {}

    def add(kind: AccessKind, weight: float, reason: str) -> None:
        scores[kind] = min(1.0, scores.get(kind, 0.0) + weight)
        reasons.setdefault(kind, []).append(reason)

    if status in STATUS_WEIGHT:
        add(AccessKind.RATE_LIMIT if status == 429 else AccessKind.FORBIDDEN, STATUS_WEIGHT[status], f"HTTP_{status}")
    elif status in {401, 407}:
        add(AccessKind.LOGIN_WALL, 0.45, f"HTTP_{status}")
    elif status == 451:
        add(AccessKind.GEOBLOCK, 0.70, "HTTP_451")

    hostname = (urlparse(final_url).hostname or "").lower()
    for vendor, kind in HOST_HINTS.items():
        if hostname == vendor or hostname.endswith("." + vendor):
            add(kind, 0.35, f"vendor_host:{vendor}")
    for header, kind in HEADER_HINTS.items():
        if header in normalized_headers:
            add(kind, 0.45, f"header:{header}")

    for kind, markers, weight in _PATTERNS:
        for marker in markers:
            if marker in body:
                add(kind, weight, f"marker:{marker}")
                break

    if len(body) < 12000 and any(score >= 0.25 for score in scores.values()):
        for kind in tuple(scores):
            add(kind, 0.15, "short_body")

    if not scores:
        return AccessVerdict(False, AccessKind.NONE, 0.0, status_code=status)

    kind, score = max(scores.items(), key=lambda item: item[1])
    if kind == AccessKind.FORBIDDEN and status == 429:
        kind = AccessKind.RATE_LIMIT
    blocked = score >= 0.60
    return AccessVerdict(
        blocked=blocked,
        kind=kind if blocked else AccessKind.NONE,
        confidence=round(score, 4),
        reasons=tuple(reasons[kind]),
        status_code=status,
    )
