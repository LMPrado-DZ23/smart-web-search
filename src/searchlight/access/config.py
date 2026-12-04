"""Access policy configuration and monotonic budget."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from searchlight.access.verdict import AccessConfigError


@dataclass
class AccessBudget:
    seconds: float
    started: float = field(default_factory=time.monotonic)

    @property
    def remaining(self) -> float:
        return max(0.0, self.seconds - (time.monotonic() - self.started))

    @property
    def expired(self) -> bool:
        return self.remaining <= 0

    def timeout_for(self, requested: float) -> float:
        """Return a positive operation timeout bounded by the global budget."""
        return max(0.001, min(float(requested), self.remaining))


@dataclass(frozen=True)
class AccessConfig:
    mode: str = "auto"
    proxies: tuple[str, ...] = ()
    browser: bool = True
    budget_seconds: float = 75.0
    jina_allowed: bool = False
    allow_insecure_tls: bool = False


def build_access_config(values: dict[str, object] | None = None) -> AccessConfig:
    """Build safe access policy from explicit values or SEARCHLIGHT_* env vars."""
    values = values or {}
    mode = str(values.get("mode", os.getenv("SEARCHLIGHT_ACCESS_MODE", "auto"))).lower()
    if mode not in {"off", "detect", "auto", "strict"}:
        raise AccessConfigError(f"Unsupported access mode: {mode}")
    raw_proxies = str(values.get("proxies", os.getenv("SEARCHLIGHT_PROXIES", "")))
    proxies = tuple(item.strip() for item in raw_proxies.split(",") if item.strip())
    raw_budget = values.get("budget_seconds", os.getenv("SEARCHLIGHT_ACCESS_BUDGET_SECONDS", "75"))
    try:
        budget = float(raw_budget)
    except (TypeError, ValueError) as exc:
        raise AccessConfigError("access budget must be numeric") from exc
    if budget <= 0:
        raise AccessConfigError("access budget must be positive")
    browser = str(values.get("browser", os.getenv("SEARCHLIGHT_ACCESS_BROWSER", "true"))).lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    jina_allowed = str(values.get("jina_allowed", os.getenv("SEARCHLIGHT_JINA_MODE", "off"))).lower() in {
        "1",
        "true",
        "yes",
        "on",
    }
    allow_insecure = str(
        values.get("allow_insecure_tls", os.getenv("SEARCHLIGHT_ALLOW_INSECURE_TLS", "false"))
    ).lower() in {"1", "true", "yes", "on"}
    return AccessConfig(mode, proxies, browser, budget, jina_allowed, allow_insecure)
