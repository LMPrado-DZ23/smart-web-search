"""In-process access diagnostics; values are sanitized and contain no content."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from threading import Lock

from searchlight.access.verdict import AccessVerdict


@dataclass
class AccessMetrics:
    _attempts: Counter[str] = field(default_factory=Counter)
    _blocked: Counter[str] = field(default_factory=Counter)
    _lock: Lock = field(default_factory=Lock)

    def record(self, verdict: AccessVerdict | None) -> None:
        kind = verdict.kind.value if verdict else "none"
        with self._lock:
            self._attempts[kind] += 1
            if verdict and verdict.blocked:
                self._blocked[kind] += 1

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            kinds = sorted(set(self._attempts) | set(self._blocked))
            return {
                "attempts_by_kind": {kind: self._attempts[kind] for kind in kinds},
                "blocked_by_kind": {kind: self._blocked[kind] for kind in kinds},
                "total_attempts": sum(self._attempts.values()),
                "total_blocked": sum(self._blocked.values()),
            }


access_metrics = AccessMetrics()
