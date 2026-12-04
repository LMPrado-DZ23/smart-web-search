"""Typed access-control outcomes."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class AccessKind(str, Enum):
    NONE = "none"
    RECAPTCHA = "recaptcha"
    HCAPTCHA = "hcaptcha"
    TURNSTILE = "turnstile"
    CLOUDFLARE = "cloudflare"
    ARKOSE = "arkose"
    ALTCHA = "altcha"
    DATADOME = "datadome"
    PERIMETERX = "perimeterx"
    AWS_WAF = "aws_waf"
    BAIDU_WAPPASS = "baidu_wappass"
    DDG_ANOMALY = "ddg_anomaly"
    PAYWALL = "paywall"
    LOGIN_WALL = "login_wall"
    GEOBLOCK = "geoblock"
    JS_REQUIRED = "js_required"
    RATE_LIMIT = "rate_limit"
    FORBIDDEN = "forbidden"


CHALLENGE_KINDS = frozenset(
    {
        AccessKind.RECAPTCHA,
        AccessKind.HCAPTCHA,
        AccessKind.TURNSTILE,
        AccessKind.CLOUDFLARE,
        AccessKind.ARKOSE,
        AccessKind.ALTCHA,
        AccessKind.DATADOME,
        AccessKind.PERIMETERX,
        AccessKind.AWS_WAF,
        AccessKind.BAIDU_WAPPASS,
        AccessKind.DDG_ANOMALY,
    }
)
RENDERIZABLE_KINDS = frozenset({AccessKind.JS_REQUIRED})
TERMINAL_KINDS = frozenset(
    {AccessKind.PAYWALL, AccessKind.LOGIN_WALL, AccessKind.GEOBLOCK}
)


@dataclass(frozen=True)
class AccessVerdict:
    blocked: bool
    kind: AccessKind = AccessKind.NONE
    confidence: float = 0.0
    sitekey: str | None = None
    reasons: tuple[str, ...] = field(default_factory=tuple)
    status_code: int | None = None

    @property
    def challenge(self) -> bool:
        return self.kind in CHALLENGE_KINDS

    @property
    def renderizable(self) -> bool:
        return self.kind in RENDERIZABLE_KINDS

    @property
    def terminal(self) -> bool:
        return self.kind in TERMINAL_KINDS


class AccessError(RuntimeError):
    def __init__(self, url: str, verdict: AccessVerdict, tier: str = "T0") -> None:
        super().__init__(f"Access blocked for {url}: {verdict.kind.value} ({tier})")
        self.url = url
        self.verdict = verdict
        self.tier = tier


class AccessBlockedError(AccessError):
    """Strict mode error for a classified access control."""


class AccessRecoveryError(AccessError):
    """Authorized recovery failed without bypassing the control."""


class AccessConfigError(ValueError):
    """Invalid access policy configuration."""
