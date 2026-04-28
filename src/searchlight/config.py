"""Configuration management for Searchlight.

Supports environment variables (SEARCHLIGHT_ prefix) and YAML config file
(~/.searchlight/config.yaml). Environment variables take precedence.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import yaml


DEFAULT_CONFIG_DIR = Path.home() / ".searchlight"
DEFAULT_CONFIG_FILE = DEFAULT_CONFIG_DIR / "config.yaml"
ENV_PREFIX = "SEARCHLIGHT_"


@dataclass
class BackendConfig:
    name: str
    enabled: bool = True
    priority: int = 99
    api_key: Optional[str] = None
    url: Optional[str] = None
    provider: Optional[str] = None


@dataclass
class CacheConfig:
    enabled: bool = True
    ttl_hours: int = 24
    max_size_mb: int = 100
    db_path: str = str(DEFAULT_CONFIG_DIR / "cache.sqlite3")


@dataclass
class SecurityConfig:
    sanitize_queries: bool = True
    blocked_domains: list[str] = field(default_factory=list)


@dataclass
class ProcessingConfig:
    extract_content: bool = True
    filter_spam: bool = True
    max_content_length: int = 10000


@dataclass
class SearchlightConfig:
    backends: list[BackendConfig] = field(default_factory=list)
    cache: CacheConfig = field(default_factory=CacheConfig)
    security: SecurityConfig = field(default_factory=SecurityConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    default_backend: str = "duckduckgo"
    verbose: bool = False

    @staticmethod
    def _env(name: str, default: Optional[str] = None) -> Optional[str]:
        return os.environ.get(f"{ENV_PREFIX}{name}", default)


def _default_backends() -> list[BackendConfig]:
    return [
        BackendConfig(name="duckduckgo", enabled=True, priority=1),
        BackendConfig(
            name="brave",
            enabled=True,
            priority=2,
            api_key=SearchlightConfig._env("BRAVE_API_KEY"),
        ),
        BackendConfig(
            name="searxng",
            enabled=False,
            priority=3,
            url=SearchlightConfig._env("SEARXNG_URL", "https://searx.be"),
        ),
        BackendConfig(
            name="byok",
            enabled=False,
            priority=4,
            provider="google",
            api_key=SearchlightConfig._env("GOOGLE_API_KEY"),
        ),
    ]


def load_yaml_config(path: Path = DEFAULT_CONFIG_FILE) -> dict:
    if not path.exists():
        return {}
    with open(path) as f:
        return yaml.safe_load(f) or {}


def _parse_backends(raw: list[dict] | None) -> list[BackendConfig]:
    if not raw:
        return _default_backends()
    result = []
    for item in raw:
        name = item.get("name", "")
        # Resolve env var references like ${SEARCHLIGHT_BRAVE_API_KEY}
        api_key = item.get("api_key")
        if api_key and isinstance(api_key, str) and api_key.startswith("${") and api_key.endswith("}"):
            env_name = api_key[2:-1]
            api_key = os.environ.get(env_name)
        result.append(BackendConfig(
            name=name,
            enabled=item.get("enabled", True),
            priority=item.get("priority", 99),
            api_key=api_key,
            url=item.get("url"),
            provider=item.get("provider"),
        ))
    return result


def load_config(config_path: Path | None = None) -> SearchlightConfig:
    path = config_path or DEFAULT_CONFIG_FILE
    raw = load_yaml_config(path)

    # Environment variable overrides
    default_backend = SearchlightConfig._env("DEFAULT_BACKEND") or raw.get("default_backend", "duckduckgo")
    verbose = SearchlightConfig._env("VERBOSE", "false").lower() in ("true", "1", "yes")

    backends = _parse_backends(raw.get("backends"))

    # Override from env vars if not in YAML
    brave_key = SearchlightConfig._env("BRAVE_API_KEY")
    if brave_key:
        for b in backends:
            if b.name == "brave":
                b.api_key = brave_key
                b.enabled = True
                break

    searxng_url = SearchlightConfig._env("SEARXNG_URL")
    if searxng_url:
        for b in backends:
            if b.name == "searxng":
                b.url = searxng_url
                b.enabled = True
                break

    google_key = SearchlightConfig._env("GOOGLE_API_KEY")
    google_cx = SearchlightConfig._env("GOOGLE_CX")
    if google_key:
        for b in backends:
            if b.name == "byok":
                b.api_key = google_key
                b.enabled = True
                if google_cx:
                    b.provider_extra = google_cx  # type: ignore[attr-defined]
                break

    cache_raw = raw.get("cache", {})
    cache = CacheConfig(
        enabled=cache_raw.get("enabled", True),
        ttl_hours=cache_raw.get("ttl_hours", 24),
        max_size_mb=cache_raw.get("max_size_mb", 100),
        db_path=cache_raw.get("db_path", str(DEFAULT_CONFIG_DIR / "cache.sqlite3")),
    )

    security_raw = raw.get("security", {})
    security = SecurityConfig(
        sanitize_queries=security_raw.get("sanitize_queries", True),
        blocked_domains=security_raw.get("blocked_domains", []),
    )

    processing_raw = raw.get("processing", {})
    processing = ProcessingConfig(
        extract_content=processing_raw.get("extract_content", True),
        filter_spam=processing_raw.get("filter_spam", True),
        max_content_length=processing_raw.get("max_content_length", 10000),
    )

    return SearchlightConfig(
        backends=backends,
        cache=cache,
        security=security,
        processing=processing,
        default_backend=default_backend,
        verbose=verbose,
    )
