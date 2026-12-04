"""Safe access-control detection for fetched web content.

This package classifies access controls. It deliberately does not solve or
evade CAPTCHA, bot-walls, paywalls, authentication, or other controls.
"""

from searchlight.access.config import AccessBudget, AccessConfig, build_access_config
from searchlight.access.detector import detect
from searchlight.access.metrics import access_metrics
from searchlight.access.verdict import (
    AccessBlockedError,
    AccessConfigError,
    AccessError,
    AccessKind,
    AccessRecoveryError,
    AccessVerdict,
)

__all__ = [
    "AccessBlockedError",
    "AccessBudget",
    "AccessConfig",
    "AccessConfigError",
    "AccessError",
    "AccessKind",
    "AccessRecoveryError",
    "AccessVerdict",
    "access_metrics",
    "build_access_config",
    "detect",
]
