# Searchlight

Free, open-source web search MCP server for AI coding tools.

[![Reproducible benchmark](https://github.com/LMPrado-DZ23/smart-web-search/actions/workflows/benchmark.yml/badge.svg?branch=feat%2Fsearchlight-next)](https://github.com/LMPrado-DZ23/smart-web-search/actions/workflows/benchmark.yml?query=branch%3Afeat%2Fsearchlight-next)

Works with **Claude Code**, **Cursor**, **Windsurf**, **VS Code Copilot**, and any MCP-compatible AI tool. Native search works without API keys — install, add one line to your MCP config, and start searching.

## Features

- **Zero key required for native search** — Free public engines include Bing, Baidu, Yandex, Brave and DuckDuckGo
- **Optional global federation** — Google CSE, operator-configured SearXNG and 17 licensed provider adapters
- **Automatic failover** — Reachability probing, bounded concurrency, timeouts, pacing and circuit breakers
- **9 MCP tools** — web search, structured search, page reading, deep research, onion search, onion reading, combined research, provider readiness, and configuration
- **Quality Site Library** — Auto-enhances queries with authoritative sources (Anthropic, OpenAI, MCP docs, LangChain, etc.)
- **Smart content extraction** — trafilatura → readability → BeautifulSoup fallback chain with quality scoring
- **JS page rendering** — Automatic Jina AI proxy fallback for JavaScript-rendered pages
- **Smart caching** — Async SQLite with dynamic TTL (time-sensitive queries cache shorter)
- **Auto-learning** — Automatically discovers and adds high-quality websites from your reading patterns
- **Security** — Automatic API key/secret detection and redaction in queries

## Installation

### Option 1: PyPI (Recommended)

```bash
pip install searchlight-mcp
```

Or with uv:

```bash
uv pip install searchlight-mcp
```

### Option 2: Install from GitHub

```bash
pip install git+https://github.com/LMPrado-DZ23/smart-web-search.git
```

## Quick Start — One-Click MCP Setup

### Claude Code

Add to `~/.claude.json` or project `.mcp.json`:

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

Or use the CLI one-liner:

```bash
claude mcp add searchlight -- python -m searchlight
```

### Cursor

Add to `.cursor/mcp.json` in your project root:

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

Or global: `~/.cursor/mcp.json`

### VS Code Copilot

Add to `.vscode/mcp.json`:

```json
{
  "servers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

### Windsurf

Add to `.windsurf/mcp.json`:

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

### Claude Desktop

Add to `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

### Generic MCP Client

Any MCP-compatible tool can use this configuration:

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"]
    }
  }
}
```

Restart your AI tool after adding the config. Searchlight's 4 tools are immediately available.

## Agent Prompts — Teach Your AI to Search Well

After installing searchlight, paste the appropriate prompt into your agent's system prompt or custom instructions so it knows **when and how to search**.

### Claude Code

Add to your `CLAUDE.md` or project `.claude/instructions.md`:

```markdown
## Web Search Guidelines
- Use `web_search` to find documentation, error solutions, current events, and comparisons.
- Use `web_read` to extract detailed content from a specific URL.
- Use `web_search_and_read` for deep research that requires reading multiple pages.
- For quick lookups, `web_search` alone is sufficient — no need to read every result.
- Use `time_range="month"` or `"week"` for current events or recent changes.
- Use `mode="preview"` to check if a page is relevant before reading the full content.
- The Quality Site Library automatically prioritizes authoritative sources for AI/developer topics.
```

### Cursor

Add to `.cursorrules` or Cursor's custom instructions:

```markdown
## Web Search
When you need current information, documentation, or solutions not in your training data:
- Use `web_search(query)` to find relevant results quickly.
- Use `web_read(url)` to read a specific page's content.
- Use `web_search_and_read(query)` for comprehensive research.
- Prefer `web_search` for quick answers; use `web_search_and_read` for in-depth analysis.
- Use `time_range="month"` for recent information.
```

### VS Code Copilot

Add to `.github/copilot-instructions.md`:

```markdown
## Web Search
- `web_search(query)`: Find information on the web. Returns titles, URLs, snippets.
- `web_read(url)`: Read a web page's content as Markdown.
- `web_search_and_read(query)`: Search and read top results in one call.
- Use web_search as the first choice. Use web_search_and_read for research tasks.
- Use time_range parameter for current events.
```

### Windsurf

Add to `.windsurfrules`:

```markdown
## Web Search
- Use web_search to find docs, error solutions, and current info.
- Use web_read to extract content from specific URLs.
- Use web_search_and_read for deep research.
- The searchlight MCP server auto-boosts results from authoritative AI/developer sources.
```

## MCP Tools

### web_search

Search the web using multiple engines. Returns Markdown-formatted results.

```python
web_search(query="Python asyncio tutorial", max_results=10, time_range="month")
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| query | string | required | Search terms (max 500 chars) |
| max_results | int | 10 | Number of results (1-20) |
| language | string | null | Language code (zh, en, ja, etc.) |
| time_range | string | null | "day", "week", "month", "year" |
| backend | string | null | Override backend for this search |

### web_search_structured

Returns the federated search as JSON with stable fields for downstream agents:
`rank`, `title`, `url`, `snippet`, `source`, `source_type`, backend, latency,
and provider errors. Use it when an application needs structured data instead of
Markdown.

It uses the same query enhancement, quality-site categories, language and
recency controls as `web_search`; the JSON envelope keeps the original query
while the provider receives the expanded search query.

### web_read

Read and extract clean Markdown content from a web page.

```python
web_read(url="https://docs.python.org/3/library/asyncio.html", max_length=10000, mode="full")
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| url | string | required | URL to read |
| max_length | int | 10000 | Maximum characters to return |
| mode | string | "full" | "preview" (headings only) or "full" |

### web_search_and_read

Search + read top results in one call. Best for deep research.

```python
web_search_and_read(query="FastAPI vs Flask comparison", max_read=2)
```

| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| query | string | required | Search query |
| max_results | int | 5 | Max search results |
| max_read | int | 2 | Pages to read (auto-extends on failure) |
| max_length | int | 10000 | Max chars per page |

### search_config

View and manage searchlight configuration.

```python
search_config(action="status")                          # Show config, cache, QSL stats
search_config(action="health_check")                    # Test engine connectivity
search_config(action="clear_cache")                     # Clear all cached results
search_config(action="set_backend", backend="bing")     # Switch default backend
```

### deep_research

Run bounded multi-angle research with traceable evidence sections:

```python
deep_research(
    query="compare Python, Rust and Go for high-concurrency services",
    max_queries=3,
    max_results=5,
    max_read=2,
)
```

The tool expands the query into a small number of deterministic angles, searches
and reads each angle, preserves partial failures, and returns the URLs collected
for the host agent to synthesize. Its limits prevent runaway crawling.

### onion_read

Read one public `.onion` URL through an explicitly configured local Tor proxy:

```python
onion_read(
    url="http://your-public-onion-address.onion/page",
    mode="preview",
)
```

This tool is disabled by default and never uses the Jina proxy. It is intended for
public read-only research; authentication, paywalls, CAPTCHA bypass and private
network access are not supported.

## Search Backends

All backends use direct HTTP scraping — **no API keys needed**.

| Backend | Description | Language |
|---------|-------------|----------|
| auto | Best available (default) | Auto-detect |
| bing | Bing International | English |
| bing_cn | Bing China | Chinese |
| baidu | Baidu Search | Chinese |
| yandex | Yandex Search | English |
| brave | Brave Search | English |
| duckduckgo | DuckDuckGo | English |
| google_cse | Google Programmable Search / Custom Search JSON API (optional official API) | Global, based on configured Programmable Search Engine |
| searxng | Operator-configured SearXNG JSON API (optional) | Global, based on the configured instance |

The `auto` backend detects language, queries reachable engines concurrently, and
fuses results with Reciprocal Rank Fusion before local relevance reranking. Engines
are probed for reachability; rate limiting and circuit breakers isolate providers
that return timeouts or `429` responses.

Google CSE is disabled unless both `GOOGLE_CSE_API_KEY` and `GOOGLE_CSE_CX` are
present. When configured, `auto` tries it first for non-Chinese queries; you can
select it explicitly with `SEARCHLIGHT_BACKEND=google_cse` or
`search_config(action="set_backend", backend="google_cse")`. It uses only the
official Google Custom Search JSON API and is subject to that API's quota and
Programmable Search Engine scope.

SearXNG is disabled unless `SEARXNG_URL` is configured. The runtime uses only
the instance's public `/search?format=json` contract, accepts local self-hosted
instances such as `http://localhost:8080`, rejects embedded credentials, and
never treats a third-party endpoint as an unlimited or license-free source.
Select it explicitly with `SEARCHLIGHT_BACKEND=searxng` or include it in
`auto` by setting `SEARXNG_URL`.

Licensed API providers are also available as opt-in runtime backends:
`tavily`, `exa`, `serper`, `serpapi`, `brave_api`, `jina`, `linkup`, `kagi`, `firecrawl`,
and `perplexity`. They read only their documented environment keys. To include
configured providers in `auto`, explicitly set, for example,
`SEARCHLIGHT_LICENSED_PROVIDERS=tavily,exa,serper,serpapi,brave_api,jina,linkup,kagi,firecrawl,perplexity`;
a key by itself never enables billable traffic. An explicit backend selection
can be used for one provider, subject to its key being present.

The endpoint-configured adapters (`langsearch`, `tinyfish`, `keenable`,
`open-websearch`, `agent-search`, and `jiro`) require both their API key and a
provider-specific `*_SEARCH_ENDPOINT`; no undocumented default URL is guessed.

`onion_search` is separate from ordinary web search. It requires the existing
Tor/onion opt-in, `SEARXNG_URL`, and a SearXNG instance whose public `onions`
category is configured. It searches only the configured public index; it does
not crawl arbitrary onion hosts or bypass authentication, paywalls, CAPTCHAs,
or other access controls.

## Quality Site Library

Searchlight includes a built-in Quality Site Library that enhances search results for AI/developer topics:

- **Query Enhancement** — Automatically adds authoritative keywords for LLM, MCP, agent, Python and known documentation ecosystems; narrowly adds `site:<official-domain>` for unambiguous public documentation queries
- **Multilingual routing** — `language` is propagated to native provider `Accept-Language` headers for `web_search`, `web_search_structured` and `web_search_and_read`
- **Recency filters** — `time_range` is propagated by all three search tools to provider-native public filters where supported (Google CSE `dateRestrict`, DuckDuckGo `df`, Brave `time`)
- **Result Boosting** — Moves results from quality domains (official docs, research papers) higher in rankings
- **Auto-Learning** — Tracks websites you read and automatically adds high-quality ones to the library

Built-in categories with curated sources:

| Category | Quality Sources |
|----------|----------------|
| LLM | OpenAI Platform, Anthropic Docs, Google AI, Hugging Face |
| MCP | modelcontextprotocol.io, Anthropic MCP Docs |
| Agents | LangChain, CrewAI, LlamaIndex |
| Anthropic | anthropic.com, docs.anthropic.com |
| Google AI | ai.google.dev, Google Cloud |
| Python | docs.python.org, PyPI, uv/Real Python |

The library is stored at `~/.searchlight/sites.json` and can be manually edited.

## Content Extraction Pipeline

```
URL → HTTP Fetch (SSL progressive degradation)
    → trafilatura (Markdown mode)
    → readability + markdownify (fallback)
    → BeautifulSoup cleanup (fallback)
    → Quality Report (5-dimension assessment)
    → Section-aware truncation
    → Cached in SQLite
```

Quality scores measure: text density, structure quality, noise-free, completeness, and HTML cleanliness. JavaScript-rendered pages automatically fall back to the Jina AI proxy for rendering.

## Configuration

Set via MCP config `env` field or shell environment:

Use [.env.example](.env.example) as the variable-name checklist. It contains no
credentials and is not loaded automatically by Searchlight; inject the values
through your process manager, MCP client, CI secret store, or a local dotenv
loader that is excluded from version control.

```bash
SEARCHLIGHT_BACKEND=auto           # Default backend
SEARCHLIGHT_CACHE_TTL=24           # Cache TTL in hours
SEARCHLIGHT_CACHE_MAX_SIZE=100     # Max cache size in MB
SEARCHLIGHT_MAX_CONTENT=10000      # Max content length in chars
SEARCHLIGHT_TIMEOUT=15             # HTTP timeout in seconds
SEARCHLIGHT_ALLOW_INSECURE_TLS=false  # Opt-in to unverified TLS on certificate failure
SEARCHLIGHT_VERBOSE=true           # Enable debug logging
```

### Enabling optional providers safely

An API key alone does not enable billable traffic. Add only the providers you
intend to use to the explicit allowlist, for example:

```bash
SEARCHLIGHT_LICENSED_PROVIDERS=tavily,exa,brave_api
```

Check the sanitized runtime view with the MCP tool `licensed_provider_status`;
it reports configuration and allowlist state, never credential values. For
deployment-specific adapters, set the corresponding `*_SEARCH_ENDPOINT` in
addition to the API key. Do not copy secrets into this README, `.env.example`,
logs, benchmark artifacts, or the repository.

### Enabling self-hosted SearXNG

Set the operator-controlled endpoint to include it in automatic federation:

```bash
SEARXNG_URL=http://127.0.0.1:8080
```

The endpoint must expose the public SearXNG JSON search contract. The CI fixture
is defined in `.github/searxng-ci-settings.yml`; production deployments should
use their own secret key and instance policy. SearXNG does not make underlying
engines unlimited or exempt from their terms and rate limits.

TLS certificates are verified by default. When a certificate fails, `web_read`
returns an error rather than silently downloading unverified content. Setting
`SEARCHLIGHT_ALLOW_INSECURE_TLS=true` enables the fallback explicitly, and the
fetch result is marked with `tls_verified=false` so callers can see the downgrade.

### Optional Tor / onion support

Public `.onion` pages are disabled by default. To enable read-only onion access,
run Tor locally and configure an explicit SOCKS5 proxy:

```bash
pip install "searchlight-mcp[tor]"
SEARCHLIGHT_ONION_ENABLED=true
SEARCHLIGHT_TOR_PROXY=socks5://127.0.0.1:9050
```

Onion access is opt-in and requires the proxy. Searchlight rejects local/private
IP targets and does not bypass authentication, paywalls, CAPTCHAs, or other
access controls.

Example with custom backend:

```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"],
      "env": {
        "SEARCHLIGHT_BACKEND": "bing"
      }
    }
  }
}
```

## Architecture

```
searchlight/
├── server.py              # MCP server + 4 tools
├── sites_library.py       # Quality Site Library (QSL)
├── config.py              # Environment-based config
├── search/
│   ├── base.py            # SearchBackend ABC + SearchResult
│   └── native.py          # Native HTTP search (7 engines)
├── reader/
│   ├── fetcher.py         # HTTP fetching + SSL fallback + Jina proxy
│   └── extractor.py       # Content extraction + QualityReport
├── processing/
│   ├── filter.py          # Dedup + spam filtering
│   └── truncator.py       # Section-aware Markdown truncation
├── cache/
│   └── sqlite.py          # Async SQLite with smart TTL
├── security/
│   └── sanitizer.py       # Secret detection in queries
└── utils/
    ├── logger.py          # Logging setup
    └── health.py          # Backend health checks
```

## Publishing

```bash
pip install build twine
python -m build
twine upload dist/*
```

## Docker

Build and run the MCP server over stdio:

```bash
docker build -t searchlight-mcp .
docker run -i --rm searchlight-mcp
```

The image runs as a non-root user and does not contain API keys. Pass authorized
provider credentials at runtime with `-e`, never in the Dockerfile or image layers.

## SBOM

The credential-free CI job generates a deterministic CycloneDX 1.5 inventory of
the installed Python environment with `scripts/generate_sbom.py` and publishes
`searchlight-sbom.json` alongside the benchmark artifacts. The generator does
not include environment values, URLs, queries, or credentials.

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

Run the multilingual retrieval benchmark:

```bash
PYTHONPATH=src python benchmarks/benchmark_search.py --limit 7 --output benchmark-report.json
```

The benchmark reports success rate, latency, result count and domain diversity.

### Reproducible competitor benchmark

The repository also contains a public comparison harness. It uses the same
versioned query set in `benchmarks/queries.json` for every configured provider
and computes precision@K, recall@K, NDCG@K, domain coverage, availability,
latency, extracted-content count, citation count and optional estimated cost.
Relevance is judged at the domain level by the dataset curator; it is explicit,
versioned and intentionally not presented as exhaustive web relevance.

Run the Searchlight-only baseline without any credentials:

```powershell
$env:PYTHONPATH = "src"
$env:SEARCHLIGHT_BENCHMARK_PROVIDERS = "searchlight"
python benchmarks/benchmark_compare.py --max-results 5 --output benchmark-report-searchlight.json
```

Run the complete matrix only after configuring the providers you are authorized
to test. Credentials are read from the environment and never written to the
repository or report:

```powershell
$env:BRAVE_SEARCH_API_KEY = "..."
$env:TAVILY_API_KEY = "..."
$env:EXA_API_KEY = "..."
$env:FIRECRAWL_API_KEY = "..."
$env:SEARXNG_URL = "https://your-instance.example"
$env:KAGI_API_KEY = "..."
$env:PERPLEXITY_API_KEY = "..."
$env:SERPER_API_KEY = "..."
$env:GOOGLE_CSE_API_KEY = "..."
$env:GOOGLE_CSE_CX = "..."
python benchmarks/benchmark_compare.py --output benchmark-report-comparison.json
```

Optional wrappers use `OPEN_WEBSEARCH_ENDPOINT`/`OPEN_WEBSEARCH_API_KEY`,
`AGENT_SEARCH_ENDPOINT`/`AGENT_SEARCH_API_KEY` and
`JIRO_SEARCH_ENDPOINT`/`JIRO_SEARCH_API_KEY`. Providers without configuration
are recorded as `not_configured`, never scored as zero and never treated as
defeated. Set `BENCHMARK_COST_<PROVIDER>_USD_PER_QUERY` to include an explicit
cost estimate; unknown pricing remains `null`.

The benchmark does not claim superiority automatically. A provider can only be
considered for a winner claim when it has complete successful coverage under the
same query set, K, timeout, region, freshness policy and rate-limit budget, with
at least three repeats plus explicit plan and cost metadata.
The raw report is evidence; conclusions must include the commit, dataset hash,
provider configuration, timestamp and any missing adapters.

#### Locked V6 dataset and rubric

The V6 benchmark uses a frozen 150-query dataset across seven categories
(`benchmarks/datasets/v6/queries.json`), with sha256 and counts recorded in
`benchmarks/datasets/v6/dataset.lock.json`. The harness verifies the lock and
aborts when the dataset drifts, so a published comparison always points at
exactly these queries. The rubric (0–3, fixed-denominator precision@K,
tuning/holdout split, kappa gate) is normative in `docs/benchmark-rubric.md`.

```powershell
$env:PYTHONPATH = "src"
python benchmarks/benchmark_compare.py `
  --queries benchmarks/datasets/v6/queries.json `
  --max-results 5 --repeats 3 --output benchmark-report-v6.json
```

Relevance is **provisional** until two independent annotators reach Cohen's
kappa ≥ 0.70; until then the ranking gate stays blocked and the numbers are
diagnostic, not a superiority claim.

Latest authorized full-dataset report (10 queries, K=5, 3 repeats):
[`benchmark-report-external-tavily-exa-perplexity-2026-12-03-r3.json`](benchmark-report-external-tavily-exa-perplexity-2026-12-03-r3.json),
generated by [GitHub Actions run 47228771610](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47228771610).
All 90 provider/query/repeat calls succeeded. Perplexity led precision (0.92),
while Perplexity and Exa tied at NDCG@5 1.0 and recall/coverage 1.0. Exa had
the lower latency (566.3 ms versus 2,482.3 ms). Tavily had 610.0 ms latency,
but lower NDCG@5 (0.3948), precision (0.28) and recall/coverage (0.6). The
report is valid evidence for this three-provider subset only; it is not proof
against every competitor. Plan labels must be real labels such as `free`, `pro`
or `team`; placeholders such as `0`, `unknown` and `n/a` are rejected by the
winner gate. A cost of `0` is allowed only when it is the actual per-query cost.
Because this artifact was generated before the placeholder-plan rule was added,
its recorded plan label `0` is retained as provenance but is not eligible for a
new strict winner claim; rerun after setting the actual plan names.

The 11-target diagnostic run is also public:
[`benchmark-report-diagnostic-11-targets-2026-12-03-r3.json`](benchmark-report-diagnostic-11-targets-2026-12-03-r3.json),
generated by [GitHub Actions run 47230192890](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47230192890).
It used the same 10 queries, K=5 and 3 repeats with `require_comparable=false`.
It is a connectivity and normalization report, not a winner claim.

The paced rerun is also public:
[`benchmark-report-diagnostic-11-targets-2026-12-03-pacing-r3.json`](benchmark-report-diagnostic-11-targets-2026-12-03-pacing-r3.json),
generated by [GitHub Actions run 47231358228](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47231358228).
It used the same dataset, 10 queries, K=5, 3 repeats and a 1-second delay
between requests. This confirms connectivity for Brave, Tavily, Exa, Kagi,
Perplexity and Serper, but does not make all targets claimable.

The post-adapter Brave diagnostic is public:
[`benchmark-report-diagnostic-brave-context-2026-12-04.json`](benchmark-report-diagnostic-brave-context-2026-12-04.json),
generated by [GitHub Actions run 47235238970](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47235238970)
on commit `f58f5f7`. It used the same dataset, K=5, 3 repeats and a 1-second
delay. Brave completed 30/30 HTTP calls, but returned zero normalized results;
each empty Web Search response recorded the redacted fallback diagnostic
`context_fallback_HTTP_400`.

The V6 F0 baseline rerun of the full eleven-target matrix is public:
[`benchmark-report-external-11-targets-2026-12-04.json`](benchmark-report-external-11-targets-2026-12-04.json),
generated by [GitHub Actions run 47235859069](https://github.com/LMPrado-DZ23/smart-web-search/actions/runs/47235859069)
on commit `21d4e75`. It repeats the same 10 queries, K=5 and 3 repeats with a 1-second
delay. Of the 330 rows, 209 were successful and 121 were not: SearXNG returned 30 JSON
errors, Open-WebSearch, Agent Search and Jiro stayed `not_configured` (90 rows), and
Firecrawl had one rate-limited call. Brave answered 30/30 HTTP requests but still
normalized zero results. `winner_claimable` remains `false`; the sanitized metric
baseline is frozen in [`benchmark-baseline-v6.json`](benchmark-baseline-v6.json).

#### Target matrix and proof status

The requested comparison target contains the following services. “Adapter”
means the repository can issue a documented request and normalize the response;
“executed” means a public report contains the same dataset, K and repeat policy.

| Target | Adapter | Executed in claimable report | Current evidence or blocker |
|---|---:|---:|---|
| Brave Search MCP | yes | no | 30/30 `ok`, but 0 normalized results; official Context fallback returned `HTTP_400` |
| Tavily MCP | yes | yes | 30/30 `ok` in the claimable subset |
| Exa MCP | yes | yes | 30/30 `ok` in the claimable subset |
| Firecrawl MCP | yes | no | 29/30 `ok` and 1 rate-limited in the F0 rerun (429 retry active); 10/30 in the earlier diagnostic |
| SearXNG MCP | yes | no | 30 JSON parsing failures; configured URL did not return SearXNG JSON |
| Open-WebSearch | experimental | no | 30/30 `not_configured`; product/domain contract unresolved |
| Agent Search MCP | experimental | no | 30/30 `not_configured`; product/domain contract unresolved |
| Kagi Search MCP | yes | no | v1 `data.search` parser fixed; 30/30 `ok`, precision 0.8667, recall/coverage 1.0 in focused rerun |
| Perplexity MCP | yes | yes | 30/30 `ok` in the claimable subset |
| Serper-search-mcp | yes | no | 30/30 `ok`; plan/cost metadata not supplied |
| Jiro Search API | experimental | no | 30/30 `not_configured`; product/domain contract unresolved |

Therefore the repository now contains a reproducible claimable proof for three
targets plus two full diagnostics of the eleven requested names and a focused
post-fix rerun. Kagi's response contract is now covered by a test and external
evidence; Brave still has a provider-side response/configuration blocker, and
the Firecrawl, SearXNG, experimental-contract and metadata blockers remain.
This is not an honest claim of
superiority over all eleven. The full claim becomes
eligible only after every target has a verified contract or explicit
`not_comparable` status, authorized credentials, the same queries/K/repeats,
valid plan labels, valid per-query costs and a published raw report.

The official contracts used by the adapters are [Brave Web Search](https://api-dashboard.search.brave.com/documentation/services/web-search),
[Brave LLM Context](https://api-dashboard.search.brave.com/documentation/services/llm-context),
[Kagi v1 OpenAPI](https://kagi.com/api/docs/openapi), and
[SearXNG Search API](https://docs.searxng.org/dev/search_api.html). The authorized external execution procedure is documented in
[`docs/benchmark-runbook.md`](docs/benchmark-runbook.md). GitHub Actions runs
the credential-free Searchlight baseline on push; the external matrix is
available only through a deliberate manual dispatch with repository secrets.

### APIs oficiais para contratar/integrar
- Commits `b4f93af`, `4020120`, `21a2f3f`, `00bebec` e `f58f5f7` → parser Kagi v1 em `data.search`, fallback oficial Brave LLM Context, ciclo de vida HTTP corrigido e diagnóstico HTTP redigido; `tests/test_comparison.py` passou com 20 testes.
- Workflow focado `47235238970` → Brave 30/30 `ok`, disponibilidade 1,0, precision/recall/NDCG/cobertura 0,0 e `context_fallback_HTTP_400` em todas as chamadas; não é aprovação funcional de resultados.

Estas são as integrações que fazem sentido para a matriz, sempre usando os
portais oficiais e planos autorizados:

| Objetivo | API oficial | Variável usada pelo benchmark |
|---|---|---|
| Busca e fetch para agentes, com modo MCP remoto | [Parallel MCP/API](https://parallel.ai/mcp) | `PARALLEL_API_KEY` |
| Índice web independente, notícias, imagens e vídeos | [Brave Search API](https://api-dashboard.search.brave.com/documentation) | `BRAVE_SEARCH_API_KEY` |
| Busca para agentes, filtros e conteúdo bruto | [Tavily Search API](https://docs.tavily.com/documentation/api-reference/endpoint/search) | `TAVILY_API_KEY` |
| Busca semântica e conteúdo relevante | [Exa Search/Contents](https://exa.ai/docs/reference/search) | `EXA_API_KEY` |
| Scrape, search, crawl e renderização JavaScript | [Firecrawl API](https://docs.firecrawl.dev/features/scrape) | `FIRECRAWL_API_KEY` |
| Metabusca auto-hospedada | [SearXNG Search API](https://docs.searxng.org/dev/search_api.html) | `SEARXNG_URL` |
| Busca premium e privacidade | [Kagi API](https://help.kagi.com/kagi/api/api.html) | `KAGI_API_KEY` |
| Respostas de pesquisa com citações | [Perplexity API](https://docs.perplexity.ai/api-reference/chat-completions) | `PERPLEXITY_API_KEY` |
| SERP estruturada | [Serper API](https://serper.dev/) | `SERPER_API_KEY` |
| SERP estruturada | [SerpApi](https://serpapi.com/) | `SERPAPI_API_KEY` |
| Busca Google Programmable Search | [Custom Search JSON API](https://developers.google.com/custom-search/v1/overview) | `GOOGLE_CSE_API_KEY` + `GOOGLE_CSE_CX` |
| Busca com texto completo dentro de cota gratuita | [LangSearch](https://langsearch.com/pricing) | `LANGSEARCH_API_KEY` + endpoint |
| Busca/fetch para agentes dentro da cota gratuita | [TinyFish](https://www.tinyfish.chat/pricing) | `TINYFISH_API_KEY` + endpoint |
| Índice web para agentes com cota inicial | [Keenable](https://keenable.ai/) | `KEENABLE_API_KEY` + endpoint |
| Respostas instantâneas factuais | [DuckDuckGo Instant Answer](https://api.duckduckgo.com/) | sem chave |

`Open-WebSearch`, `Agent Search MCP` e `Jiro Search API` não identificam um
único contrato oficial inequívoco apenas pelo nome. Não se deve comprar ou
integrar um endpoint homônimo sem confirmar o repositório, domínio do
fornecedor, política de dados, SLA e formato da API. O benchmark aceita esses
provedores por `OPEN_WEBSEARCH_ENDPOINT`, `AGENT_SEARCH_ENDPOINT` e
`JIRO_SEARCH_ENDPOINT` como adaptadores experimentais, sem afirmar que sejam os
produtos pretendidos.

Para cada API paga, registre fora do Git: plano, região, data, preço por
consulta, limite de requisições, política de retenção e versão do contrato.
Nunca coloque chaves, tokens ou arquivos de cobrança no repositório.

### Candidatos gratuitos ou keyless

Também podemos usar estas fontes para ampliar a cobertura inicial, com as
limitações documentadas:

| Serviço | Situação verificada | Uso recomendado |
|---|---|---|
| [Parallel MCP](https://parallel.ai/mcp) | `web_search`, `web_fetch` e `web_decisions` podem começar sem chave; há limites menores e `web_research` requer login/chave | Conector MCP remoto opcional; não confundir acesso keyless com uso ilimitado |
| [DuckDuckGo Instant Answer](https://api.duckduckgo.com/) | Sem chave, mas retorna respostas instantâneas/tópicos; não é uma API de busca web completa | Fallback factual complementar, não benchmark principal de SERP |
| [TinyFish Search/Fetch](https://www.tinyfish.chat/pricing) | Busca e fetch com preço zero dentro das cotas publicadas; cadastro/chave e limites continuam existindo | Extração e busca auxiliares |
| [LangSearch](https://langsearch.com/pricing) | Plano gratuito com chave, limite diário de tokens e limite inicial de requisições | Busca com texto de página e filtros |
| [Keenable](https://keenable.ai/) | Chave gratuita com cota publicada; a cota e os preços podem mudar | Comparação de índice dedicado para agentes |
| SearXNG auto-hospedado | Sem custo de licença e sem cota de um provedor central, mas os engines subjacentes têm limites e termos próprios | Privacidade, controle e federação local |

Nenhuma dessas opções deve ser descrita como “acesso irrestrito”. O benchmark
registra limites, falhas, autenticação necessária e custo real por execução.

Run with verbose logging:

```bash
SEARCHLIGHT_VERBOSE=true python -m searchlight
```

## License

MIT
