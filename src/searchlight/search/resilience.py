"""Small dependency-free resilience primitives for remote search engines."""

from __future__ import annotations

import asyncio
import json
import time
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class CircuitBreaker:
    failure_threshold: int = 3
    recovery_seconds: float = 60.0
    failures: int = 0
    opened_at: float | None = None

    @property
    def is_open(self) -> bool:
        if self.opened_at is None:
            return False
        if time.monotonic() - self.opened_at >= self.recovery_seconds:
            self.opened_at = None
            self.failures = 0
            return False
        return True

    def record_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def record_failure(self) -> None:
        self.failures += 1
        if self.failures >= self.failure_threshold:
            self.opened_at = time.monotonic()


@dataclass
class RequestPacer:
    min_interval_seconds: float = 0.0
    last_request_at: float = 0.0

    async def wait(self) -> None:
        import asyncio

        delay = self.min_interval_seconds - (time.monotonic() - self.last_request_at)
        if delay > 0:
            await asyncio.sleep(delay)
        self.last_request_at = time.monotonic()


@dataclass
class ResilienceMetrics:
    """Sanitized in-process counters for resilience behavior."""

    counters: Counter[str] | None = None

    def __post_init__(self) -> None:
        if self.counters is None:
            self.counters = Counter()

    def record(self, event: str) -> None:
        self.counters[event] += 1

    def snapshot(self) -> dict[str, int]:
        return dict(sorted(self.counters.items()))


resilience_metrics = ResilienceMetrics()


class ResilienceHistory:
    """Bounded, secret-free persistence for aggregate metric snapshots."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    async def append(self, path: str, snapshot: dict[str, int], max_entries: int = 1000) -> None:
        if not path or max_entries < 1:
            return
        record = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "resilience": {str(key): int(value) for key, value in sorted(snapshot.items())},
        }
        async with self._lock:
            await asyncio.to_thread(self._append_sync, path, record, max_entries)

    async def read(self, path: str, limit: int = 100) -> list[dict]:
        if not path or limit < 1:
            return []
        async with self._lock:
            return await asyncio.to_thread(self._read_sync, path, limit)

    @staticmethod
    def _append_sync(path: str, record: dict, max_entries: int) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        rows: list[str] = []
        if target.exists():
            rows = target.read_text(encoding="utf-8").splitlines()[-max_entries + 1 :]
        rows.append(json.dumps(record, ensure_ascii=False, sort_keys=True))
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text("\n".join(rows) + "\n", encoding="utf-8")
        temporary.replace(target)

    @staticmethod
    def _read_sync(path: str, limit: int) -> list[dict]:
        target = Path(path)
        if not target.exists():
            return []
        entries: list[dict] = []
        for line in target.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                value = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict) and isinstance(value.get("resilience"), dict):
                entries.append(value)
        return entries


resilience_history = ResilienceHistory()
