"""Network-free long-window load harness for NativeBackend resilience."""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time

from searchlight.search.native import NativeBackend
from searchlight.search.resilience import resilience_metrics


async def run(requests: int, concurrency: int) -> dict[str, object]:
    backend = NativeBackend()
    backend.TOTAL_TIMEOUT = 2.0
    backend.SINGLE_ENGINE_TIMEOUT = 0.5
    backend.MAX_CONCURRENCY = 4
    backend._reachability_cache = {name: True for name in backend._ENGINE_ENDPOINTS}
    backend._reachability_ts = time.monotonic()
    for pacer in backend._pacers.values():
        pacer.min_interval_seconds = 0
    resilience_metrics.counters.clear()

    async def fake_engine(query: str, _max_results: int) -> list[dict[str, str]]:
        await asyncio.sleep(0.001)
        return [{
            "title": "controlled result",
            "url": "https://example.test/result",
            "snippet": query,
        }]

    backend._build_failover_chain = lambda _query: [("engine-a", fake_engine), ("engine-b", fake_engine)]
    gate = asyncio.Semaphore(concurrency)

    async def one(index: int) -> float:
        async with gate:
            started = time.perf_counter()
            await backend.federated_search(f"controlled-{index}", max_results=3)
            return (time.perf_counter() - started) * 1000

    timings = await asyncio.gather(*(one(index) for index in range(requests)))
    return {
        "requests": requests,
        "concurrency": concurrency,
        "p50_ms": round(statistics.median(timings), 4),
        "p95_ms": round(sorted(timings)[max(0, int(len(timings) * 0.95) - 1)], 4),
        "max_ms": round(max(timings), 4),
        "resilience": resilience_metrics.snapshot(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requests", type=int, default=200)
    parser.add_argument("--concurrency", type=int, default=16)
    args = parser.parse_args()
    if args.requests <= 0 or args.concurrency <= 0:
        raise SystemExit("requests and concurrency must be positive")
    print(json.dumps(asyncio.run(run(args.requests, args.concurrency)), sort_keys=True))


if __name__ == "__main__":
    main()
