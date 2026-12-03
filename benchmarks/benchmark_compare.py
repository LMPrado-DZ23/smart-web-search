"""Run the same public query set against configured search providers.

Examples:
    PYTHONPATH=src python benchmarks/benchmark_compare.py --output report.json
    $env:BRAVE_SEARCH_API_KEY = ...  # set outside the repository only

Only Searchlight is guaranteed to run without credentials. Providers without
configuration are reported as ``not_configured`` and are excluded from winner
claims; this prevents an incomplete matrix from looking like a victory.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from comparison import BenchmarkQuery, adapters, score_response


def load_queries(path: Path) -> list[BenchmarkQuery]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [BenchmarkQuery(item["id"], item["language"], item["query"], tuple(item["relevant_domains"])) for item in data]


async def run_comparison(queries: list[BenchmarkQuery], max_results: int, limit: int | None = None) -> dict:
    selected = queries[:limit] if limit else queries
    rows = []
    for adapter in adapters():
        for case in selected:
            response = await adapter.search(case.query, max_results)
            rows.append(score_response(response, case, max_results))
    configured_rows = [row for row in rows if row["status"] == "ok"]
    providers: dict[str, dict] = {}
    for row in rows:
        bucket = providers.setdefault(row["provider"], {"status_counts": {}, "rows": []})
        bucket["status_counts"][row["status"]] = bucket["status_counts"].get(row["status"], 0) + 1
        bucket["rows"].append(row)
    for provider, bucket in providers.items():
        successful = [row for row in bucket["rows"] if row["status"] == "ok"]
        costs = [row["estimated_cost_usd"] for row in successful]
        bucket["summary"] = {
            "configured": bool(successful) or "not_configured" not in bucket["status_counts"],
            "availability": round(len(successful) / len(selected), 4) if selected else 0.0,
            "mean_precision_at_k": round(sum(row["precision_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_recall_at_k": round(sum(row["recall_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_ndcg_at_k": round(sum(row["ndcg_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_coverage": round(sum(row["coverage"] for row in successful) / len(successful), 4) if successful else None,
            "mean_latency_ms": round(sum(row["latency_ms"] for row in successful) / len(successful), 1) if successful else None,
            "mean_extracted_count": round(sum(row["extracted_count"] for row in successful) / len(successful), 2) if successful else None,
            "mean_citation_count": round(sum(row["citation_count"] for row in successful) / len(successful), 2) if successful else None,
            "estimated_cost_usd": sum(costs) if costs and all(cost is not None for cost in costs) else None,
        }
    return {
        "schema_version": "1.0",
        "methodology": {
            "query_count": len(selected),
            "k": max_results,
            "relevance_unit": "relevant domain judged by dataset curator; not exhaustive web relevance",
            "winner_rule": "no winner unless provider is configured and has complete successful coverage",
            "credential_policy": "environment only; values are never serialized",
        },
        "providers": providers,
        "rows": rows,
        "configured_success_count": len(configured_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=Path(__file__).with_name("queries.json"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = asyncio.run(run_comparison(load_queries(args.queries), max(1, args.max_results), args.limit))
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    print(encoded if "utf" in (sys.stdout.encoding or "").lower() else json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
