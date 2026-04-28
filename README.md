# Searchlight

Free, open-source web search MCP server for AI coding tools.

Works with Claude Code, Cursor, Windsurf, and any MCP-compatible AI tool. Zero configuration required — install, add one line to your MCP config, and start searching.

## Features

- **Zero cost** — Free search backends (DuckDuckGo, Brave free tier, SearXNG)
- **Zero config** — Works out of the box with DuckDuckGo as default
- **4 search backends** with automatic failover (DDG → Brave → SearXNG → Google BYOK)
- **4 MCP tools** — `web_search`, `web_read`, `web_search_and_read`, `search_config`
- **Smart content extraction** — trafilatura + readability + BeautifulSoup fallback
- **SQLite caching** — repeated queries return instantly from cache
- **Security** — automatic API key/secret detection and redaction in queries
- **Async** — parallel page fetching for `web_search_and_read`

## Installation

```bash
pip install searchlight
```

## Quick Start

Add to your MCP config:

**Claude Code** (`~/.claude.json` or project `.mcp.json`):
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

**Cursor** (`.cursor/mcp.json`):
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

That's it. Restart your AI tool and searchlight's 4 tools are available.

## MCP Tools

### web_search
Search the web and return results as Markdown.
```
web_search(query="Python asyncio tutorial", max_results=10, language="en", time_range="month")
```

### web_read
Read and extract content from a web page.
```
web_read(url="https://docs.python.org/3/library/asyncio.html", max_length=10000)
```

### web_search_and_read
Search + read top results in one call. Returns combined content from multiple pages.
```
web_search_and_read(query="FastAPI vs Flask 2024", max_read=2)
```

### search_config
View and manage search configuration, cache, and backend status.
```
search_config(action="status")      # Show current config
search_config(action="health_check") # Test all backends
search_config(action="clear_cache")  # Clear cache
search_config(action="quota")        # Show API quota
```

## Search Backends

| Backend | Free Quota | Config Required | Stability |
|---------|-----------|-----------------|-----------|
| DuckDuckGo | Unlimited | None | Medium (anti-scraping) |
| Brave Search | 2,000/month | API Key | High |
| SearXNG | Unlimited | Instance URL | Varies |
| Google BYOK | 100/day | API Key + CX | High |

Backends are tried in priority order. If one fails, the next is used automatically.

## Configuration (Optional)

### Environment Variables

Set via MCP config `env` field or shell:

```bash
SEARCHLIGHT_BRAVE_API_KEY=xxx          # Brave Search API key
SEARCHLIGHT_SEARXNG_URL=https://...    # SearXNG instance URL
SEARCHLIGHT_GOOGLE_API_KEY=xxx         # Google Custom Search key
SEARCHLIGHT_GOOGLE_CX=xxx              # Google Custom Search CX
SEARCHLIGHT_DEFAULT_BACKEND=duckduckgo # Default backend
SEARCHLIGHT_VERBOSE=true               # Enable debug logging
```

Example with Brave API key:
```json
{
  "mcpServers": {
    "searchlight": {
      "command": "python",
      "args": ["-m", "searchlight"],
      "env": {
        "SEARCHLIGHT_BRAVE_API_KEY": "your-brave-api-key"
      }
    }
  }
}
```

### Config File

For advanced configuration, create `~/.searchlight/config.yaml`:

```yaml
backends:
  - name: duckduckgo
    enabled: true
    priority: 1
  - name: brave
    enabled: true
    priority: 2
    api_key: ${SEARCHLIGHT_BRAVE_API_KEY}
  - name: searxng
    enabled: false
    url: https://searx.be

cache:
  enabled: true
  ttl_hours: 24
  max_size_mb: 100

security:
  sanitize_queries: true
  blocked_domains: []

processing:
  extract_content: true
  filter_spam: true
  max_content_length: 10000
```

## Security

Searchlight automatically detects and redacts common secret patterns in search queries:
- AWS Access Keys (`AKIA...`)
- GitHub Tokens (`ghp_...`, `github_pat_...`)
- OpenAI API Keys (`sk-...`)
- Google API Keys (`AIza...`)
- Bearer tokens, passwords in connection strings

## Development

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## License

MIT
