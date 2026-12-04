"""Ablation of the shared post-processing pipeline on the locked V6 dataset.

Fetches each query once, then re-applies the post-processing stages to the same
candidate pool. That isolates dedup/filter/rerank from the search backend, so a
difference cannot be attributed to a different retrieval.

Example:
    $env:PYTHONPATH = "src"
    python benchmarks/ablation.py --category doc_lookup --split holdout --output benchmark-ablation-v6.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

try:
    from benchmarks.benchmark_dataset import load_locked_queries
except ModuleNotFoundError:  # direct ``python benchmarks/ablation.py``
    from benchmark_dataset import load_locked_queries

from searchlight.processing.pipeline import PipelineOptions, postprocess
from searchlight.processing.ranking import canonical_url
from searchlight.sites_library import enhance_query

K = 5
MAX_RESULTS = 10

VARIANTS: dict[str, PipelineOptions | None] = {
    "raw": PipelineOptions(deduplicate=False, filter=False, rerank=False, boost=False),
    "dedup": PipelineOptions(deduplicate=True, filter=False, rerank=False, boost=False),
    "dedup_filter": PipelineOptions(deduplicate=True, filter=True, rerank=False, boost=False),
    "full": PipelineOptions(deduplicate=True, filter=True, rerank=True, boost=False),
    "intent": None,  # resolved per query by the intent policy
}


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().removeprefix("www.")


def _unique_canonical(urls: list[str]) -> list[str]:
    """Collapse duplicate pages before scoring.

    Without this, a variant that keeps the same relevant page twice scores
    higher than one that deduplicates correctly — the metric would reward
    repetition instead of relevance.
    """
    seen: set[str] = set()
    unique: list[str] = []
    for url in urls:
        key = canonical_url(url)
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(url)
    return unique


def is_relevant(url: str, domains: list[str]) -> bool:
    host = _host(url)
    return any(host == domain.lower() or host.endswith("." + domain.lower()) for domain in domains)


def precision_at_k(urls: list[str], domains: list[str], k: int = K) -> float:
    if k <= 0:
        raise ValueError("k must be positive")
    return sum(1 for url in urls[:k] if is_relevant(url, domains)) / k


def reciprocal_rank(urls: list[str], domains: list[str]) -> float:
    for position, url in enumerate(urls, start=1):
        if is_relevant(url, domains):
            return 1.0 / position
    return 0.0


async def run_ablation(
    queries: list[dict],
    search,
    *,
    k: int = K,
    max_results: int = MAX_RESULTS,
    retrieval_results: int | None = None,
    quality_boost: bool = False,
    enhance_retrieval_query: bool = False,
) -> dict:
    rows: list[dict] = []
    for query in queries:
        retrieval_query = (
            enhance_query(query["query"])[0] if enhance_retrieval_query else query["query"]
        )
        candidates = await search(retrieval_query, retrieval_results or max_results)
        row = {
            "id": query["id"],
            "category": query["category"],
            "split": query["split"],
            "variants": {},
        }
        matched_categories = enhance_query(query["query"])[1] if quality_boost else []
        for name, options in VARIANTS.items():
            processed = postprocess(
                query["query"],
                candidates,
                limit=max_results,
                matched_categories=matched_categories,
                options=options,
            )
            returned = [result.url for result in processed]
            urls = _unique_canonical(returned)
            row["variants"][name] = {
                "precision_at_k": round(precision_at_k(urls, query["relevant_domains"], k), 4),
                "reciprocal_rank": round(reciprocal_rank(urls, query["relevant_domains"]), 4),
                "results": len(urls),
                "returned": len(returned),
                "candidates": len(candidates),
            }
        rows.append(row)

    summary = {
        name: {
            "mean_precision_at_k": round(
                statistics.fmean(row["variants"][name]["precision_at_k"] for row in rows), 4
            ),
            "mean_reciprocal_rank": round(
                statistics.fmean(row["variants"][name]["reciprocal_rank"] for row in rows), 4
            ),
            "mean_results": round(
                statistics.fmean(row["variants"][name]["results"] for row in rows), 2
            ),
            "queries_with_relevant": sum(
                1 for row in rows if row["variants"][name]["reciprocal_rank"] > 0
            ),
        }
        for name in VARIANTS
    }
    return {"queries": len(rows), "k": k, "max_results": max_results, "summary": summary, "rows": rows}


def _git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
    except Exception:
        return None


def _select(entries: list[dict], category: str, split: str, limit: int | None) -> list[dict]:
    selected = [
        item
        for item in entries
        if (not category or item["category"] == category) and (not split or item["split"] == split)
    ]
    return selected[:limit] if limit else selected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--queries",
        type=Path,
        default=Path(__file__).resolve().parent / "datasets" / "v6" / "queries.json",
    )
    parser.add_argument("--category", default="doc_lookup")
    parser.add_argument("--split", default="holdout")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-results", type=int, default=MAX_RESULTS)
    parser.add_argument(
        "--retrieval-results",
        type=int,
        help="candidate pool size before post-processing; defaults to --max-results",
    )
    parser.add_argument(
        "--quality-boost",
        action="store_true",
        help="apply the configured quality-site categories during post-processing",
    )
    parser.add_argument(
        "--enhance-retrieval-query",
        action="store_true",
        help="use the production quality-site query expansion before retrieval",
    )
    parser.add_argument("--k", type=int, default=K)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    entries, lock = load_locked_queries(args.queries)
    queries = _select(entries, args.category, args.split, args.limit)
    if not queries:
        raise SystemExit("no queries matched the filter")

    from searchlight.search.native import NativeBackend

    backend = NativeBackend()

    async def search(query: str, max_results: int):
        return await backend.federated_search(query, max_results=max_results)

    if args.retrieval_results is not None and args.retrieval_results < args.max_results:
        raise SystemExit("--retrieval-results must be >= --max-results")
    result = asyncio.run(
        run_ablation(
            queries,
            search,
            k=args.k,
            max_results=args.max_results,
            retrieval_results=args.retrieval_results,
            quality_boost=args.quality_boost,
            enhance_retrieval_query=args.enhance_retrieval_query,
        )
    )
    report = {
        "schema": "searchlight-ablation/1",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": _git_commit(),
        "dataset": str(args.queries),
        "dataset_sha256": lock.get("sha256"),
        "category": args.category,
        "split": args.split,
        "relevance_status": lock.get("relevance_status", "unknown"),
        "pipeline_order": ["deduplicate", "filter", "rerank", "boost"],
        "retrieval_results": args.retrieval_results or args.max_results,
        "quality_boost": args.quality_boost,
        "enhance_retrieval_query": args.enhance_retrieval_query,
        **result,
    }
    encoded = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
