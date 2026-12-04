"""Quality Site Library — curated high-quality websites for search enhancement.

Loads from ~/.searchlight/sites.json, creates defaults on first run.
Provides query enhancement (keyword injection), result boosting, and auto-learning.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from searchlight.search.base import SearchResult

logger = logging.getLogger("searchlight.sites")

DEFAULT_CONFIG_DIR = Path.home() / ".searchlight"
SITES_FILE = DEFAULT_CONFIG_DIR / "sites.json"

# Auto-learning thresholds
AUTO_LEARN_MIN_READS = 3
AUTO_LEARN_MIN_QUALITY = 0.70

# In-memory cache
_cached_sites: dict | None = None

DEFAULT_SITES_DATA: dict[str, Any] = {
    "version": 1,
    "categories": {
        "llm": {
            "name": "Large Language Models",
            "keywords": [
                "llm", "language model", "gpt", "claude", "gemini", "openai",
                "anthropic", "transformer", "大模型", "语言模型",
            ],
            "sites": [
                {"domain": "platform.openai.com", "name": "OpenAI Platform", "type": "Official", "add_keywords": ["openai"], "boost": True},
                {"domain": "docs.anthropic.com", "name": "Anthropic Docs", "type": "Docs", "add_keywords": ["anthropic claude"], "boost": True},
                {"domain": "ai.google.dev", "name": "Google AI", "type": "Docs", "add_keywords": ["google gemini"], "boost": True},
                {"domain": "huggingface.co", "name": "Hugging Face", "type": "Official", "add_keywords": ["huggingface"], "boost": True},
            ],
        },
        "mcp": {
            "name": "Model Context Protocol",
            "keywords": ["mcp", "model context protocol", "mcp server", "mcp tool", "mcp client"],
            "sites": [
                {"domain": "modelcontextprotocol.io", "name": "MCP Specification", "type": "Official", "add_keywords": ["model context protocol specification"], "boost": True},
                {"domain": "github.com/modelcontextprotocol", "name": "MCP GitHub", "type": "GitHub", "add_keywords": [], "boost": True},
                {"domain": "docs.anthropic.com", "name": "Anthropic MCP Docs", "type": "Docs", "add_keywords": ["anthropic mcp"], "boost": True},
            ],
        },
        "agent": {
            "name": "AI Agent Frameworks",
            "keywords": [
                "agent", "agentic", "tool use", "function calling", "skill",
                "ai agent", "agent framework", "crewai", "langchain", "llamaindex",
                "autogpt", "agent 代理", "智能体",
            ],
            "sites": [
                {"domain": "docs.langchain.com", "name": "LangChain Docs", "type": "Docs", "add_keywords": ["langchain"], "boost": True},
                {"domain": "python.langchain.com", "name": "LangChain Python", "type": "Docs", "add_keywords": ["langchain python"], "boost": True},
                {"domain": "docs.crewai.com", "name": "CrewAI Docs", "type": "Docs", "add_keywords": ["crewai"], "boost": True},
                {"domain": "developers.llamaindex.ai", "name": "LlamaIndex Docs", "type": "Docs", "add_keywords": ["llamaindex"], "boost": True},
            ],
        },
        "skills": {
            "name": "Agent Skills & Plugins",
            "keywords": [
                "skill", "claude skill", "agent skill", "skills", "plugin",
                "skill.sh", "awesome skill", "gstack", "superpowers",
            ],
            "sites": [
                {"domain": "skills.sh", "name": "Skills.sh Directory", "type": "Directory", "add_keywords": ["agent skills directory"], "boost": True},
                {"domain": "github.com/anthropics/skills", "name": "Anthropic Official Skills", "type": "GitHub", "add_keywords": ["anthropic skills"], "boost": True},
                {"domain": "github.com/VoltAgent/awesome-agent-skills", "name": "Awesome Agent Skills", "type": "GitHub", "add_keywords": ["awesome agent skills"], "boost": True},
                {"domain": "github.com/obra/superpowers", "name": "Superpowers (gstack)", "type": "GitHub", "add_keywords": ["gstack superpowers"], "boost": True},
                {"domain": "github.com/agentskills/agentskills", "name": "Agent Skills Spec", "type": "GitHub", "add_keywords": ["agent skills specification"], "boost": True},
            ],
        },
        "anthropic": {
            "name": "Anthropic Ecosystem",
            "keywords": [
                "anthropic", "claude", "claude code", "claude desktop", "claude api",
                "cowork", "claude sonnet", "claude opus", "claude haiku",
                "claude skill", "claude plugin",
            ],
            "sites": [
                {"domain": "www.anthropic.com", "name": "Anthropic", "type": "Official", "add_keywords": ["anthropic"], "boost": True},
                {"domain": "docs.anthropic.com", "name": "Anthropic Docs", "type": "Docs", "add_keywords": ["anthropic claude"], "boost": True},
                {"domain": "status.anthropic.com", "name": "Anthropic Status", "type": "Official", "add_keywords": [], "boost": False},
                {"domain": "github.com/anthropics/skills", "name": "Anthropic Skills", "type": "GitHub", "add_keywords": ["anthropic skills"], "boost": True},
            ],
        },
        "google_ai": {
            "name": "Google AI",
            "keywords": ["google ai", "gemini", "google gemini", "vertex ai", "ai studio", "bard"],
            "sites": [
                {"domain": "ai.google.dev", "name": "Google AI Dev", "type": "Docs", "add_keywords": ["google ai developer"], "boost": True},
                {"domain": "cloud.google.com", "name": "Google Cloud AI", "type": "Docs", "add_keywords": ["gcp vertex ai"], "boost": True},
            ],
        },
        "python": {
            "name": "Python Ecosystem",
            "keywords": ["python", "pip", "pypi", "python package", "uv", "pydantic", "fastapi"],
            "sites": [
                {"domain": "docs.python.org", "name": "Python Docs", "type": "Official", "add_keywords": ["python official documentation"], "boost": True},
                {"domain": "pypi.org", "name": "PyPI", "type": "Official", "add_keywords": ["pypi"], "boost": True},
                {"domain": "docs.astral.sh", "name": "Astral (uv)", "type": "Docs", "add_keywords": ["uv python"], "boost": True},
                {"domain": "realpython.com", "name": "Real Python", "type": "Blog", "add_keywords": [], "boost": True},
                {"domain": "fastapi.tiangolo.com", "name": "FastAPI", "type": "Docs", "add_keywords": ["fastapi"], "boost": True},
            ],
        },
        "dev_tools": {
            "name": "Developer Tools",
            "keywords": [
                "github", "docker", "kubernetes", "k8s", "terraform", "git",
                "vscode", "neovim", "ide", "ci/cd", "devops",
            ],
            "sites": [
                {"domain": "docs.github.com", "name": "GitHub Docs", "type": "Docs", "add_keywords": ["github"], "boost": True},
                {"domain": "docs.docker.com", "name": "Docker Docs", "type": "Docs", "add_keywords": ["docker"], "boost": True},
                {"domain": "kubernetes.io", "name": "Kubernetes Docs", "type": "Docs", "add_keywords": ["kubernetes"], "boost": True},
            ],
        },
    },
    "learned": {
        "domain_reads": {},
        "auto_added": [],
    },
}


def load_sites(force_reload: bool = False) -> dict:
    """Load the quality site library from disk, creating defaults if needed."""
    global _cached_sites
    if _cached_sites is not None and not force_reload:
        return _cached_sites

    if SITES_FILE.exists():
        try:
            data = json.loads(SITES_FILE.read_text(encoding="utf-8"))
            _cached_sites = data
            return data
        except (json.JSONDecodeError, OSError) as e:
            logger.warning(f"Failed to load sites.json: {e}, using defaults")

    # Create default
    DEFAULT_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(json.dumps(DEFAULT_SITES_DATA))  # deep copy
    save_sites(data)
    _cached_sites = data
    return data


def save_sites(data: dict) -> None:
    """Atomically write sites.json to disk."""
    global _cached_sites
    DEFAULT_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    # Atomic write: write to temp file then rename
    fd, tmp_path = tempfile.mkstemp(dir=str(DEFAULT_CONFIG_DIR), suffix=".json.tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, str(SITES_FILE))
    except Exception:
        os.unlink(tmp_path) if os.path.exists(tmp_path) else None
        raise
    _cached_sites = data


DOC_QUERY_TERMS = frozenset(
    {
        "api",
        "config",
        "configuration",
        "doc",
        "docs",
        "documentation",
        "guide",
        "handbook",
        "manual",
        "reference",
        "recommendation",
        "rfc",
        "spec",
        "specification",
        "tutorial",
    }
)

# Narrow, unambiguous mappings used only for documentation/reference queries.
# These are discovery hints, not access controls: the user's original query is
# preserved and public search engines remain responsible for the result set.
DOC_SITE_HINTS: tuple[tuple[str, str], ...] = (
    ("python", "docs.python.org"),
    ("fastapi", "fastapi.tiangolo.com"),
    ("sqlalchemy", "docs.sqlalchemy.org"),
    ("pydantic", "docs.pydantic.dev"),
    ("httpx", "python-httpx.org"),
    ("requests", "requests.readthedocs.io"),
    ("numpy", "numpy.org"),
    ("pandas", "pandas.pydata.org"),
    ("rust", "doc.rust-lang.org"),
    ("golang", "go.dev"),
    ("go", "pkg.go.dev"),
    ("typescript", "typescriptlang.org"),
    ("react", "react.dev"),
    ("node.js", "nodejs.org"),
    ("nodejs", "nodejs.org"),
    ("dockerfile", "docs.docker.com"),
    ("docker", "docs.docker.com"),
    ("kubernetes", "kubernetes.io"),
    ("git", "git-scm.com"),
    ("postgresql", "postgresql.org"),
    ("sqlite", "sqlite.org"),
    ("redis", "redis.io"),
    ("openapi", "spec.openapis.org"),
    ("json schema", "json-schema.org"),
    ("rfc", "rfc-editor.org"),
    ("wcag", "w3.org"),
    ("nist", "nist.gov"),
    ("gdpr", "eur-lex.europa.eu"),
)


def enhance_query(query: str) -> tuple[str, list[str]]:
    """Match query against categories and inject relevant keywords.

    Returns:
        (enhanced_query, matched_category_ids)
    """
    sites = load_sites()
    query_lower = query.lower()
    matched_categories: list[str] = []
    keywords_to_add: list[str] = []

    for cat_id, cat_data in sites.get("categories", {}).items():
        cat_keywords = cat_data.get("keywords", [])
        # Check if any category keyword appears in the query
        if any(kw in query_lower for kw in cat_keywords):
            matched_categories.append(cat_id)
            # Collect add_keywords from all sites in this category
            for site in cat_data.get("sites", []):
                for kw in site.get("add_keywords", []):
                    if kw and kw not in keywords_to_add and kw not in query_lower:
                        keywords_to_add.append(kw)

    enhanced_parts = [query]
    if keywords_to_add:
        enhanced_parts.append(" ".join(keywords_to_add))

    query_tokens = set(re.findall(r"[\w\u00C0-\uFFFF]+", query_lower))
    if query_tokens & DOC_QUERY_TERMS and "site:" not in query_lower:
        for hint, domain in DOC_SITE_HINTS:
            if re.search(rf"(?<!\w){re.escape(hint)}(?!\w)", query_lower):
                enhanced_parts.append(f"site:{domain}")
                break

    return " ".join(enhanced_parts), matched_categories


def _extract_domain(url: str) -> str:
    """Extract the lowercased host from a URL, without port or leading ``www.``."""
    try:
        host = (urlparse(url).hostname or "").lower().rstrip(".")
    except ValueError:
        return url
    if not host:
        return url
    return host.removeprefix("www.")


def _domain_matches(domain: str, hint: str) -> bool:
    """Match a host by exact name or real subdomain — never by substring.

    ``evil-anthropic.com`` must not match ``anthropic.com``; only equality or a
    dot-delimited suffix does.
    """
    domain = domain.lower().strip().rstrip(".")
    hint = hint.lower().strip().rstrip(".")
    if not domain or not hint:
        return False
    return domain == hint or domain.endswith("." + hint)


def boost_results(
    results: list[SearchResult],
    matched_categories: list[str],
) -> list[SearchResult]:
    """Boost results from quality domains by moving them higher in ranking.

    Results from matched categories' domains are moved before non-matching results.
    Relative order within each group is preserved (stable partition).
    """
    if not matched_categories:
        return results

    sites = load_sites()
    boosted_domains: set[str] = set()

    for cat_id in matched_categories:
        cat_data = sites.get("categories", {}).get(cat_id, {})
        for site in cat_data.get("sites", []):
            if site.get("boost", False):
                boosted_domains.add(site["domain"])

    if not boosted_domains:
        return results

    # Stable partition: boosted first, rest after
    boosted: list[SearchResult] = []
    rest: list[SearchResult] = []

    for r in results:
        domain = _extract_domain(r.url)
        if any(_domain_matches(domain, bd) for bd in boosted_domains):
            boosted.append(r)
        else:
            rest.append(r)

    return boosted + rest


def record_domain_read(domain: str, quality_score: float) -> str | None:
    """Track a domain read for auto-learning.

    After AUTO_LEARN_MIN_READS reads with avg quality >= AUTO_LEARN_MIN_QUALITY,
    auto-adds the domain to the best-matching category.

    Returns:
        Category ID if auto-added, None otherwise.
    """
    sites = load_sites()
    learned = sites.setdefault("learned", {"domain_reads": {}, "auto_added": []})
    domain_reads = learned.setdefault("domain_reads", {})
    auto_added = learned.setdefault("auto_added", [])

    # Skip if already in the library
    all_domains = set()
    for cat_data in sites.get("categories", {}).values():
        for site in cat_data.get("sites", []):
            all_domains.add(site["domain"])
    if domain in all_domains or domain in auto_added:
        return None

    # Track this read
    entry = domain_reads.setdefault(domain, {"count": 0, "total_quality": 0.0})
    entry["count"] += 1
    entry["total_quality"] += quality_score
    domain_reads[domain] = entry

    # Check threshold
    if entry["count"] >= AUTO_LEARN_MIN_READS:
        avg_quality = entry["total_quality"] / entry["count"]
        if avg_quality >= AUTO_LEARN_MIN_QUALITY:
            category_id = _auto_add_domain(sites, domain, avg_quality)
            if category_id:
                auto_added.append(domain)
                save_sites(sites)
                logger.info(f"QSL auto-learned: added {domain} to category '{category_id}' (avg quality: {avg_quality:.0%})")
                return category_id

    save_sites(sites)
    return None


def _auto_add_domain(sites: dict, domain: str, avg_quality: float) -> str | None:
    """Auto-add a domain to the best-matching category based on domain name heuristics."""
    domain_lower = domain.lower()

    # Heuristic mapping: domain → category
    domain_hints: dict[str, str] = {
        "openai.com": "llm",
        "anthropic.com": "anthropic",
        "google.dev": "google_ai",
        "cloud.google.com": "google_ai",
        "langchain.com": "agent",
        "crewai.com": "agent",
        "llamaindex.ai": "agent",
        "huggingface.co": "llm",
        "python.org": "python",
        "pypi.org": "python",
        "astral.sh": "python",
        "github.com/anthropics/skills": "skills",
        "github.com/VoltAgent": "skills",
        "github.com/obra/superpowers": "skills",
        "github.com/agentskills": "skills",
        "skills.sh": "skills",
        "github.com": "dev_tools",
        "docker.com": "dev_tools",
        "kubernetes.io": "dev_tools",
        "modelcontextprotocol.io": "mcp",
    }

    # Find matching category. Hints with a path cannot match a bare host and are
    # skipped; host hints match by exact name or real subdomain only.
    category_id = "dev_tools"  # default fallback
    for hint_domain, hint_cat in domain_hints.items():
        if "/" in hint_domain:
            continue
        if _domain_matches(domain_lower, hint_domain):
            category_id = hint_cat
            break

    cat_data = sites.get("categories", {}).get(category_id)
    if not cat_data:
        return None

    # Check not already present
    existing_domains = {s["domain"] for s in cat_data.get("sites", [])}
    if domain in existing_domains:
        return None

    # Add the site. Auto-learned domains never receive a trust boost: extraction
    # quality measures how well a page parsed, not whether the source is credible.
    new_site = {
        "domain": domain,
        "name": domain.split(".")[0].title(),
        "type": "Auto-learned",
        "add_keywords": [],
        "boost": False,
    }
    cat_data.setdefault("sites", []).append(new_site)
    return category_id


def generate_instructions() -> str:
    """Generate MCP instructions text including QSL guidance and usage strategy."""
    sites = load_sites()
    categories = sites.get("categories", {})

    base = (
        "Free web search MCP server. 4 tools: web_search, web_read, web_search_and_read, search_config.\n\n"
        "## When to use each tool:\n"
        "- **web_search**: First choice for finding info. Returns titles, URLs, snippets. Fast (<1s).\n"
        "- **web_read**: Read a specific URL's content as Markdown. Use when you have a URL or need detailed page content.\n"
        "- **web_search_and_read**: Search + read top results in one call. Best for deep research or comparisons.\n"
        "- **search_config**: Check engine health, switch backend, view stats.\n\n"
        "## Search strategy:\n"
        "- For quick lookups: web_search alone is sufficient.\n"
        "- For detailed research: web_search first, then web_read the best results.\n"
        "- For comprehensive answers: web_search_and_read (slower but thorough).\n"
        "- Use mode='preview' in web_read to check page relevance before reading fully.\n"
        "- Use time_range='month' or 'week' for current events.\n\n"
        "## Quality Site Library:\n"
        "Queries about AI/developer topics are auto-enhanced with authoritative keywords. "
        "Results from quality domains (official docs, research papers) are boosted.\n\n"
        "Quality sources by topic:"
    )

    parts: list[str] = []
    for cat_data in categories.values():
        site_names = [s["name"] for s in cat_data.get("sites", []) if s.get("boost", False)]
        if site_names:
            names = ", ".join(site_names[:4])  # max 4 per category
            parts.append(f"- {cat_data['name']}: {names}")

    return base + "\n" + "\n".join(parts)


def get_qsl_stats() -> dict[str, Any]:
    """Return QSL statistics for the status display."""
    sites = load_sites()
    categories = sites.get("categories", {})
    learned = sites.get("learned", {})

    total_sites = sum(len(c.get("sites", [])) for c in categories.values())
    tracked = len(learned.get("domain_reads", {}))
    auto_added = len(learned.get("auto_added", []))

    return {
        "categories": len(categories),
        "total_sites": total_sites,
        "tracked_domains": tracked,
        "auto_added": auto_added,
    }
