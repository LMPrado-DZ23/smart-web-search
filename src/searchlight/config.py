"""Configuration management for Searchlight v2.

Environment variables only (SEARCHLIGHT_ prefix). No YAML config file needed.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from searchlight.search.native import NativeBackend

logger = logging.getLogger("searchlight.config")

DEFAULT_CONFIG_DIR = Path.home() / ".searchlight"
ENV_PREFIX = "SEARCHLIGHT_"

ALL_BACKENDS = set(NativeBackend.AVAILABLE_BACKENDS)


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"{ENV_PREFIX}{name}", default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(f"{ENV_PREFIX}{name}", str(default)))
    except (ValueError, TypeError):
        return default


@dataclass
class SearchlightConfig:
    backend: str = "auto"
    cache_ttl_hours: int = 24
    cache_max_size_mb: int = 100
    max_content_length: int = 10000
    verbose: bool = False
    timeout_seconds: int = 15
    tor_proxy: str = ""
    onion_enabled: bool = False
    metrics_history_enabled: bool = True
    metrics_history_max_entries: int = 1000

    @property
    def cache_db_path(self) -> str:
        return str(DEFAULT_CONFIG_DIR / "cache.sqlite3")

    @property
    def sites_db_path(self) -> str:
        return str(DEFAULT_CONFIG_DIR / "sites.json")

    @property
    def metrics_history_path(self) -> str:
        return str(DEFAULT_CONFIG_DIR / "resilience-metrics.jsonl")

    @classmethod
    def from_env(cls) -> SearchlightConfig:
        verbose = _env("VERBOSE", "false").lower() in ("true", "1", "yes")
        onion_enabled = _env("ONION_ENABLED", "false").lower() in ("true", "1", "yes")
        metrics_history_enabled = _env("METRICS_HISTORY", "true").lower() in ("true", "1", "yes")
        backend = _env("BACKEND", "auto")
        if backend not in ALL_BACKENDS:
            raise ValueError(f"Unknown backend: {backend}. Available: {sorted(ALL_BACKENDS)}")
        return cls(
            backend=backend,
            cache_ttl_hours=_env_int("CACHE_TTL", 24),
            cache_max_size_mb=_env_int("CACHE_MAX_SIZE", 100),
            max_content_length=_env_int("MAX_CONTENT", 10000),
            verbose=verbose,
            timeout_seconds=_env_int("TIMEOUT", 15),
            tor_proxy=_env("TOR_PROXY", ""),
            onion_enabled=onion_enabled,
            metrics_history_enabled=metrics_history_enabled,
            metrics_history_max_entries=max(1, _env_int("METRICS_HISTORY_MAX", 1000)),
        )


def load_config() -> SearchlightConfig:
    """Load configuration from environment variables."""
    return SearchlightConfig.from_env()
