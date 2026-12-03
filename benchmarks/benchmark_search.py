"""Run a small reproducible Searchlight retrieval benchmark.

Usage:
    PYTHONPATH=src python benchmarks/benchmark_search.py --limit 6

The benchmark measures the local system only. Competitor adapters can be added
later without putting API keys in the repository.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlsplit

from searchlight.search.native import NativeBackend

QUERIES = [
    ("en", "Python asyncio official documentation"),
    ("pt", "como configurar autenticação JWT no FastAPI"),
    ("es", "documentación oficial de Kubernetes"),
    ("fr", "documentation Python traitement asynchrone"),
    ("zh", "Python 异步编程 官方文档"),
    ("ja", "Python 非同期プログラミング ドキュメント"),
    ("ar", "توثيق بايثون البرمجة غير المتزامنة"),
]


@dataclass
class CaseResult:
    language: str
    query: str
    elapsed_ms: int
    result_count: int
    unique_domains: int
    backend: str
    errors: list[str]


async def run_case(language: str, query: str, max_results: int) -> CaseResult:
    started = time.monotonic()
    backend = NativeBackend()
    try:
        results = await backend.federated_search(query, max_results=max_results)
        domains = {urlsplit(item.url).netloc.lower() for item in results if item.url}
        return CaseResult(language, query, int((time.monotonic() - started) * 1000), len(results), len(domains), backend.name, [])
    except Exception as exc:
        return CaseResult(language, query, int((time.monotonic() - started) * 1000), 0, 0, backend.name, [type(exc).__name__])


async def run_benchmark(limit: int, max_results: int) -> dict:
    selected = QUERIES[: max(1, min(limit, len(QUERIES)))]
    semaphore = asyncio.Semaphore(2)

    async def bounded(language: str, query: str) -> CaseResult:
        async with semaphore:
            return await run_case(language, query, max_results)

    cases = await asyncio.gather(*(bounded(language, query) for language, query in selected))
    successful = [case for case in cases if not case.errors]
    return {
        "query_count": len(cases),
        "successful_count": len(successful),
        "success_rate": len(successful) / len(cases),
        "avg_latency_ms": round(sum(case.elapsed_ms for case in cases) / len(cases), 1),
        "avg_result_count": round(sum(case.result_count for case in cases) / len(cases), 1),
        "cases": [asdict(case) for case in cases],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=len(QUERIES))
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = asyncio.run(run_benchmark(args.limit, args.max_results))
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if "utf" not in (sys.stdout.encoding or "").lower():
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print(encoded)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
