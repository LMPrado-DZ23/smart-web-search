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
import hashlib
import json
import os
import platform
import random
import statistics
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

MIN_REPEATS_FOR_WINNER = 3

try:
    from benchmarks.benchmark_dataset import load_locked_queries
    from benchmarks.comparison import (
        BenchmarkQuery,
        adapters,
        provider_env_key,
        score_response,
        valid_plan_label,
    )
except ModuleNotFoundError:  # direct ``python benchmarks/benchmark_compare.py``
    from benchmark_dataset import load_locked_queries
    from comparison import (
        BenchmarkQuery,
        adapters,
        provider_env_key,
        score_response,
        valid_plan_label,
    )


def load_queries(path: Path) -> list[BenchmarkQuery]:
    data, _lock = load_locked_queries(path)
    return [BenchmarkQuery(item["id"], item["language"], item["query"], tuple(item["relevant_domains"])) for item in data]


def bootstrap_ci(values: list[float], iterations: int = 1000) -> list[float | None]:
    if not values:
        return [None, None]
    if len(values) == 1:
        value = round(values[0], 4)
        return [value, value]
    rng = random.Random(0)
    samples = []
    for _ in range(iterations):
        sample = [values[rng.randrange(len(values))] for _ in values]
        samples.append(sum(sample) / len(sample))
    samples.sort()
    return [round(samples[int(iterations * 0.025)], 4), round(samples[int(iterations * 0.975) - 1], 4)]


def pairwise_comparisons(rows: list[dict]) -> list[dict]:
    successful = [row for row in rows if row["status"] == "ok"]
    providers = sorted({row["provider"] for row in successful})
    comparisons = []
    for index, provider_a in enumerate(providers):
        left = {(row["query_id"], row.get("repeat", 1)): row for row in successful if row["provider"] == provider_a}
        for provider_b in providers[index + 1:]:
            right = {(row["query_id"], row.get("repeat", 1)): row for row in successful if row["provider"] == provider_b}
            common = sorted(set(left) & set(right))
            metrics = {}
            for metric in ("precision_at_k", "recall_at_k", "ndcg_at_k", "latency_ms"):
                deltas = [left[key][metric] - right[key][metric] for key in common]
                metrics[metric] = {
                    "mean_delta_a_minus_b": round(sum(deltas) / len(deltas), 4) if deltas else None,
                    "bootstrap_ci95": bootstrap_ci(deltas),
                    "a_wins": sum(delta > 0 for delta in deltas),
                    "ties": sum(delta == 0 for delta in deltas),
                    "b_wins": sum(delta < 0 for delta in deltas),
                }
            comparisons.append({"provider_a": provider_a, "provider_b": provider_b, "common_rows": len(common), "metrics": metrics})
    return comparisons


def build_run_metadata(query_path: Path, max_results: int, limit: int | None, repeats: int = 1) -> dict:
    """Build provenance without reading or serializing any credential value."""
    commit = os.getenv("GITHUB_SHA")
    if not commit:
        result = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=False)
        commit = result.stdout.strip() or "unknown"
    return {
        "timestamp_utc": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "git_commit": commit,
        "dataset_sha256": hashlib.sha256(query_path.read_bytes()).hexdigest(),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "max_results": max_results,
        "limit": limit,
        "repeats": repeats,
        "provider_filter": os.getenv("SEARCHLIGHT_BENCHMARK_PROVIDERS") or "all",
        "region": os.getenv("BENCHMARK_REGION", "unspecified"),
        "freshness_policy": os.getenv("BENCHMARK_FRESHNESS_POLICY", "provider-default"),
        "rate_limit_policy": os.getenv("BENCHMARK_RATE_LIMIT_POLICY", "sequential; provider-default timeout"),
        "request_delay_seconds": os.getenv("BENCHMARK_REQUEST_DELAY_SECONDS", "0"),
    }


def dry_run_metadata(adapter) -> dict:
    """Expose readiness flags without exposing credential or policy values."""
    provider_key = provider_env_key(adapter.name)
    cost_variable = f"BENCHMARK_COST_{provider_key}_USD_PER_QUERY"
    plan_variable = f"BENCHMARK_PLAN_{provider_key}"
    return {
        "provider": adapter.name,
        "configured": getattr(adapter, "configured", lambda: True)(),
        "credential_variable": getattr(adapter, "env_key", None) or None,
        "endpoint_variable": getattr(adapter, "endpoint_env", None) or None,
        "cost_variable": cost_variable,
        "cost_configured": bool(os.getenv(cost_variable)),
        "plan_variable": plan_variable,
        "plan_configured": bool(os.getenv(plan_variable)),
    }


def plan_metadata_status(value: str | None) -> str:
    """Classify plan metadata without returning the configured value."""
    if not value or not value.strip():
        return "missing"
    if not valid_plan_label(value):
        return "placeholder"
    return "valid"


async def run_comparison(
    queries: list[BenchmarkQuery],
    max_results: int,
    limit: int | None = None,
    run_metadata: dict | None = None,
    repeats: int = 1,
) -> dict:
    selected = queries[:limit] if limit else queries
    rows = []
    for adapter in adapters():
        for case in selected:
            for repeat in range(1, max(1, repeats) + 1):
                response = await adapter.search(case.query, max_results)
                row = score_response(response, case, max_results)
                row["repeat"] = repeat
                rows.append(row)
                delay_value = os.getenv(f"BENCHMARK_DELAY_{provider_env_key(adapter.name)}_SECONDS") or os.getenv("BENCHMARK_REQUEST_DELAY_SECONDS", "0")
                try:
                    delay_seconds = max(0.0, float(delay_value))
                except ValueError:
                    delay_seconds = 0.0
                if delay_seconds:
                    await asyncio.sleep(delay_seconds)
    configured_rows = [row for row in rows if row["status"] == "ok"]
    providers: dict[str, dict] = {}
    for row in rows:
        bucket = providers.setdefault(row["provider"], {"status_counts": {}, "rows": []})
        bucket["status_counts"][row["status"]] = bucket["status_counts"].get(row["status"], 0) + 1
        bucket["rows"].append(row)
    for provider, bucket in providers.items():
        successful = [row for row in bucket["rows"] if row["status"] == "ok"]
        costs = [row["estimated_cost_usd"] for row in successful]
        plan = os.getenv(f"BENCHMARK_PLAN_{provider.upper().replace('-', '_')}")
        bucket["summary"] = {
            "configured": bool(successful) or "not_configured" not in bucket["status_counts"],
            "availability": round(len(successful) / (len(selected) * max(1, repeats)), 4) if selected else 0.0,
            "mean_precision_at_k": round(sum(row["precision_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_recall_at_k": round(sum(row["recall_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_ndcg_at_k": round(sum(row["ndcg_at_k"] for row in successful) / len(successful), 4) if successful else None,
            "mean_coverage": round(sum(row["coverage"] for row in successful) / len(successful), 4) if successful else None,
            "mean_latency_ms": round(sum(row["latency_ms"] for row in successful) / len(successful), 1) if successful else None,
            "latency_stddev_ms": round(statistics.pstdev(row["latency_ms"] for row in successful), 1) if len(successful) > 1 else 0.0 if successful else None,
            "mean_extracted_count": round(sum(row["extracted_count"] for row in successful) / len(successful), 2) if successful else None,
            "mean_citation_count": round(sum(row["citation_count"] for row in successful) / len(successful), 2) if successful else None,
            "estimated_cost_usd": sum(costs) if costs and all(cost is not None for cost in costs) else None,
            "cost_complete": bool(successful) and all(cost is not None for cost in costs),
            "plan": plan,
        }
    complete = []
    winner_candidates = []
    winner_blockers = []
    for provider, bucket in providers.items():
        summary = bucket["summary"]
        if not summary["configured"]:
            winner_blockers.append(f"{provider}: not_configured")
            continue
        if summary["availability"] != 1.0:
            winner_blockers.append(f"{provider}: incomplete_coverage")
            continue
        if not summary["cost_complete"]:
            winner_blockers.append(f"{provider}: incomplete_cost_metadata")
        if plan_metadata_status(summary["plan"]) != "valid":
            winner_blockers.append(f"{provider}: {plan_metadata_status(summary['plan'])}_plan_metadata")
        if summary["configured"] and summary["availability"] == 1.0:
            candidate = {
                "provider": provider,
                "ndcg_at_k": summary["mean_ndcg_at_k"],
                "precision_at_k": summary["mean_precision_at_k"],
                "recall_at_k": summary["mean_recall_at_k"],
                "latency_ms": summary["mean_latency_ms"],
            }
            complete.append(candidate)
            if summary["cost_complete"] and valid_plan_label(summary["plan"]):
                winner_candidates.append(candidate)
    sort_key = lambda item: (-item["ndcg_at_k"], -item["precision_at_k"], -item["recall_at_k"], item["latency_ms"])
    complete.sort(key=sort_key)
    winner_candidates.sort(key=sort_key)
    return {
        "schema_version": "1.0",
        "run": run_metadata or {},
        "methodology": {
            "query_count": len(selected),
            "k": max_results,
            "repeats": max(1, repeats),
            "relevance_unit": "relevant domain judged by dataset curator; not exhaustive web relevance",
            "winner_rule": "no winner unless the full dataset has complete successful coverage for at least two providers, at least three repeats, explicit plans and per-query costs",
            "credential_policy": "environment only; values are never serialized",
        },
        "providers": providers,
        "leaderboard": complete,
        "pairwise_comparisons": pairwise_comparisons(rows),
        "winner_candidates": winner_candidates,
        "winner_claimable": len(winner_candidates) >= 2 and limit is None and repeats >= MIN_REPEATS_FOR_WINNER,
        "winner_blockers": winner_blockers,
        "winner_reason": (
            "complete dataset, at least two complete providers, three or more repeats, explicit plans and per-query costs"
            if len(winner_candidates) >= 2 and limit is None and repeats >= MIN_REPEATS_FOR_WINNER
            else "requires full dataset, at least two complete providers, three or more repeats, explicit plans and per-query costs"
        ),
        "rows": rows,
        "configured_success_count": len(configured_rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queries", type=Path, default=Path(__file__).with_name("queries.json"))
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-results", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--dry-run", action="store_true", help="show provider configuration without making network calls")
    parser.add_argument("--require-comparable", action="store_true", help="exit nonzero unless the full comparable matrix is claimable")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.dry_run:
        print(json.dumps([dry_run_metadata(adapter) for adapter in adapters()], ensure_ascii=False, indent=2))
        return
    max_results = max(1, args.max_results)
    repeats = max(1, args.repeats)
    report = asyncio.run(
        run_comparison(
            load_queries(args.queries),
            max_results,
            args.limit,
            build_run_metadata(args.queries, max_results, args.limit, repeats),
            repeats,
        )
    )
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    print(encoded if "utf" in (sys.stdout.encoding or "").lower() else json.dumps(report, ensure_ascii=True, indent=2))
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    if args.require_comparable and not report["winner_claimable"]:
        raise SystemExit("external matrix is incomplete: configure at least two providers with full coverage, plan and cost")


if __name__ == "__main__":
    main()
