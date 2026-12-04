# Benchmark rubric and dataset policy (V6 / F2)

This document freezes **how relevance is judged and how metrics are computed** for the V6
benchmark. It is normative for any report that claims a comparison.

## Dataset identity

- File: `benchmarks/datasets/v6/queries.json` (150 queries).
- Lock: `benchmarks/datasets/v6/dataset.lock.json` — sha256 of the dataset bytes, counts per
  category, split counts, curator and provenance. Any dataset edit must update the lock in the
  same commit; `benchmark_compare.load_queries` fails closed when the hash does not match.
- Composition (fixed): 40 `doc_lookup`, 30 `web_general`, 25 `pt_br`, 20 `science`, 15 `news`,
  10 `documents`, 10 `resilience`.
- Split: 90 `tuning` / 60 `holdout`. Tuning queries may inform diagnostics; **holdout is used
  only to report**. Removing or replacing a holdout query requires a changelog entry and an
  explicit note in the report, because it invalidates comparisons with earlier runs.
- Relevance status: **provisional**. Domains were chosen by the curator from official
  documentation and public reference pages; they have **not** yet been validated by two
  independent annotators, so the relevance gate stays blocked and no ranking superiority can
  be claimed from these numbers.

## What counts as useful

A result is useful when it is **not empty**, **on-topic for the query**, has **at least one URL
that is valid and reachable at evaluation time**, and contains a **relevant excerpt**. Access
that cannot be verified (challenge, paywall, timeout) is recorded separately and is not counted
as relevance.

## Rubric (0–3)

| Score | Anchor |
|---:|---|
| 0 | Off-topic, empty, error page, or URL does not resolve to the expected resource |
| 1 | Topically related but does not answer the query (e.g., a general homepage) |
| 2 | Answers the query partially, or answers it on a page that requires extra navigation |
| 3 | Directly answers the query with the expected authoritative content |

Domain-level judgement: a result is scored by the best rubric level its domain can provide for
that query. Domains are matched by **host or real subdomain**, never by substring.

## Annotation protocol

1. Pool the results for a query, anonymize provider names, shuffle deterministically.
2. Two annotators score independently with the rubric above.
3. Compute Cohen's kappa. **kappa ≥ 0.70** is required to treat the relevance as validated;
   below that, the query set stays provisional and the ranking gate is blocked.
4. Disagreements are adjudicated and recorded; adjudicated scores replace the two raw scores.
5. An LLM judge may only be used when calibrated against the human sample and identified as
   such in the report; uncalibrated automated judgement is exploratory, never a gate.

## Metrics

- **precision@K**: relevant results in the top K divided by **K (fixed denominator)**, so an
  empty response scores 0 instead of being silently dropped.
- **recall@K**: relevant results retrieved divided by the curated relevant set; reported only
  when the relevant set is defined.
- **NDCG@K**: graded gain (2^score − 1) with logarithmic discount, normalized by the ideal
  ordering.
- **coverage**: share of queries with at least one useful result.
- **availability**: share of provider/query calls with a successful response.
- **latency**: p50/p95/p99 per provider, reported separately from availability.
- **failures by class**: `not_configured`, `blocked_by_auth`, `rate_limited`, `transient_error`,
  `error`, `captcha_required`.
- **cost**: per-query cost only when a real price exists; unknown cost stays `null`.

## Claim rules

`winner_claimable` requires: complete dataset coverage under the same K, window and repetition
policy; at least three repeats; an explicit plan label and a real per-query cost for every
provider in the claim; and validated relevance. Missing credentials are `NOT_MEASURED`, never a
defeat. A report may describe a subset, but it must say so and must not generalize.

## Running

```powershell
$env:PYTHONPATH = "src"
python benchmarks/benchmark_compare.py `
  --queries benchmarks/datasets/v6/queries.json `
  --max-results 5 --repeats 3 `
  --output benchmark-report-v6.json
```

The loader verifies `dataset.lock.json` before running; a drifted dataset aborts the run.
