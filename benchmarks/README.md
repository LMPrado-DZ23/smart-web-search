# Searchlight benchmarks

Run a public-web smoke benchmark across several languages:

```powershell
$env:PYTHONPATH = "src"
python benchmarks/benchmark_search.py --limit 7 --output benchmark-report.json
```

The report measures query success rate, latency, result count, and domain
diversity. Never put API keys in benchmark files or reports.

## Public comparison benchmark

`queries.json` is the versioned, shared query set. Each case includes a
language and curator-judged relevant domain(s). `comparison.py` contains the
metrics and adapters; `benchmark_compare.py` executes the matrix.

```powershell
$env:PYTHONPATH = "src"
$env:SEARCHLIGHT_BENCHMARK_PROVIDERS = "searchlight"
python benchmarks/benchmark_compare.py --output benchmark-report-searchlight.json
```

The matrix recognizes Searchlight, Parallel, Brave, Tavily, Exa, Firecrawl,
SearXNG, Open-WebSearch, Agent Search, Kagi, Perplexity, Serper, SerpApi, Jina, Linkup, Jiro,
Google Programmable Search, LangSearch, TinyFish, Keenable and DuckDuckGo Instant Answer. API-backed
providers require credentials or endpoints supplied through environment
variables documented in the root README. Unconfigured providers are reported as
`not_configured` and excluded from rankings.

Inspect provider configuration without making network calls or reading
credential values:

```powershell
$env:PYTHONPATH = "src"
python benchmarks/benchmark_compare.py --dry-run
```

DuckDuckGo Instant Answer is intentionally labeled as a complementary factual
source, not a full SERP provider. Parallel's keyless MCP endpoint is not called
by the credential-free CI job; its API adapter is opt-in when an authorized API
key is provided.

The report includes precision@K, recall@K, NDCG@K, coverage, availability,
latency, extracted-content count, citation count and optional cost estimates.
NDCG de-duplicates repeated hits from the same judged domain. It is not valid to
compare reports unless the query file, K, region, freshness, timeout, rate
limits, provider plan and timestamp are recorded alongside the report.
Every report now includes a `run` manifest with the UTC timestamp, Git commit,
SHA-256 of `queries.json`, Python/platform, provider filter, region, freshness
policy, rate-limit policy, request delay and repetition count. This makes provenance checkable
without exposing credentials. Use `--repeats N` to measure variability; every
row records its repetition and each provider summary includes latency standard
deviation.
Set `BENCHMARK_REQUEST_DELAY_SECONDS` or the provider-specific
`BENCHMARK_DELAY_<PROVIDER>_SECONDS` to respect authorized rate limits. The
external workflow defaults to one second between calls; a run must retain the
same delay policy for fair comparison.
The JSON also contains a `leaderboard`, sorted by NDCG, precision, recall and
latency. `winner_claimable` remains false until at least two configured
providers achieve complete successful coverage on the full query dataset and
have at least three repeats plus explicit plan and per-query cost metadata; a
`--limit` smoke run can never declare a winner, and a Searchlight-only run can
never declare itself superior.

It also emits `pairwise_comparisons` keyed by the same query/repeat pairs.
Each metric includes the mean delta, deterministic bootstrap 95% interval and
win/tie/loss counts, so a conclusion can inspect paired evidence rather than
only comparing independent provider averages.

Firecrawl uses the official v2 search contract and normalizes its grouped
`data.web` response, including Markdown extraction. Kagi uses the official v1
search contract with Bearer authentication and the `workflow: search` payload.
The adapters retain endpoint overrides for authorized compatible deployments.

## Interpretation rules

- A missing provider is not a score of zero.
- A provider with partial failures cannot win the complete-coverage comparison.
- Costs are `null` unless `BENCHMARK_COST_<PROVIDER>_USD_PER_QUERY` is supplied;
  a winner claim also requires a real `BENCHMARK_PLAN_<PROVIDER>` label for every
  candidate. Placeholder labels such as `0`, `unknown` and `n/a` are rejected;
  `0` is valid as a cost only when it is the actual price per query.
- Domain judgments are a reproducible sample, not a claim of exhaustive web
  relevance.
- When a winner cannot be claimed, `winner_blockers` reports provider-level
  reasons such as incomplete coverage, incomplete cost metadata, or missing/
  placeholder plan metadata without exposing configured values.
- Results prove measured behavior for one run; they do not prove permanent
  superiority over a changing commercial service.

The GitHub Actions workflow `.github/workflows/benchmark.yml` repeats the
credential-free Searchlight baseline on every push to `master` and on manual
dispatch. It uploads the JSON report as an artifact. Provider APIs are not
called by CI unless a separate authorized workflow is intentionally added with
secrets and an explicit cost/region policy.

Use `python benchmarks/benchmark_compare.py --dry-run` to audit readiness. It
reports only provider names, variable names and boolean flags for credentials,
endpoints, costs and plans; it never prints the values.
