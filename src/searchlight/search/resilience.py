"""Small dependency-free resilience primitives for remote search engines."""

from __future__ import annotations

import time
from dataclasses import dataclass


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
