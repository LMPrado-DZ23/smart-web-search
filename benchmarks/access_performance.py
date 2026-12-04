"""Controlled F6-CORE detector overhead measurement.

This benchmark is local and network-free. It measures T0 classification on a
valid long article and compares p95 with the frozen F0 mean search latency when
that artifact is available. It is diagnostic, not a live-service SLO.
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

from searchlight.access.detector import detect


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(len(ordered) * fraction) - 1))
    return ordered[index]


def measure(samples: int, warmup: int) -> dict[str, object]:
    html = "<html><body><article>" + ("valid article content " * 500) + "</article></body></html>"
    timings: list[float] = []
    for index in range(samples + warmup):
        started = time.perf_counter_ns()
        verdict = detect(html, 200, "https://example.test/article", {"content-type": "text/html"})
        elapsed_ms = (time.perf_counter_ns() - started) / 1_000_000
        if index >= warmup:
            timings.append(elapsed_ms)
        if verdict.blocked:
            raise RuntimeError("valid control page was classified as blocked")
    return {
        "samples": samples,
        "p50_ms": round(statistics.median(timings), 4),
        "p95_ms": round(percentile(timings, 0.95), 4),
        "max_ms": round(max(timings), 4),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=int, default=1000)
    parser.add_argument("--warmup", type=int, default=100)
    parser.add_argument("--baseline", type=Path, default=Path("benchmark-baseline-v6.json"))
    args = parser.parse_args()
    if args.samples <= 0 or args.warmup < 0:
        raise SystemExit("samples must be positive and warmup cannot be negative")

    result = measure(args.samples, args.warmup)
    if args.baseline.exists():
        baseline = json.loads(args.baseline.read_text(encoding="utf-8"))
        mean_latency = baseline["ci_searchlight_baseline"]["metrics"]["searchlight"]["mean_latency_ms"]
        result["baseline_mean_search_ms"] = mean_latency
        result["ten_percent_budget_ms"] = round(mean_latency * 0.10, 4)
        result["within_ten_percent_of_baseline_mean"] = result["p95_ms"] <= mean_latency * 0.10
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
