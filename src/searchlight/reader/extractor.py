"""Content extractor — extract main text from HTML using trafilatura + readability."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

import trafilatura
from bs4 import BeautifulSoup
from readability import Document

logger = logging.getLogger("searchlight.reader.extractor")

JS_MARKERS = ["__NEXT_DATA__", "ng-app", "data-reactroot", "__NUXT__", "data-svelte", "data-v-app"]

_NOISE_KEYWORDS = [
    "cookie consent", "gdpr", "subscribe to our", "newsletter",
    "accept cookies", "privacy policy", "sign up for", "log in to",
    "navigation menu", "skip to content", "this site uses cookies",
]

@dataclass
class QualityReport:
    overall: float
    density: float
    structure: float
    noise_free: float
    complete: float
    html_clean: float
    is_js_rendered: bool = False

    def __str__(self) -> str:
        if self.is_js_rendered:
            return "N/A (JavaScript-rendered page. Content requires browser rendering.)"
        return (
            f"{self.overall:.0%} "
            f"(density: {self.density:.0%}, structure: {self.structure:.0%}, "
            f"clean: {self.noise_free:.0%}, complete: {self.complete:.0%})"
        )


@dataclass
class QualityReport:
    overall: float
    density: float
    structure: float
    noise_free: float
    complete: float
    html_clean: float
    is_js_rendered: bool = False

    def __str__(self) -> str:
        if self.is_js_rendered:
            return "N/A (JavaScript-rendered page. Content requires browser rendering.)"
        return (
            f"{self.overall:.0%} "
            f"(density: {self.density:.0%}, structure: {self.structure:.0%}, "
            f"clean: {self.noise_free:.0%}, complete: {self.complete:.0%})"
        )


@dataclass
class ExtractedContent:
    title: str
    text: str
    method: str  # "trafilatura" | "readability" | "beautifulsoup" | "failed"
    success: bool = True
    quality_score: float = 0.0
    quality_report: "QualityReport | None" = None


def _assess_quality(text: str, html: str = "") -> "QualityReport":
    if not text or len(text.strip()) < 10:
        is_js = bool(html) and any(marker in html for marker in JS_MARKERS)
        return QualityReport(0, 0, 0, 0, 0, 0, is_js_rendered=is_js)

    total_chars = len(text)
    non_ws = len(re.sub(r'\s+', '', text))
    unique_chars = len(set(text.replace('\n', '').replace(' ', '')))
    density = min(1.0, (non_ws / max(total_chars, 1)) * 0.7 + (min(unique_chars, 50) / 50) * 0.3)

    h_count = len(re.findall(r'^#{1,3}\s+', text, re.MULTILINE))
    list_count = len(re.findall(r'^[\-\*]\s+', text, re.MULTILINE))
    code_count = text.count('```') // 2
    struct_raw = (h_count * 0.15 + list_count * 0.05 + code_count * 0.1) / max(total_chars / 500, 1)
    structure = min(1.0, struct_raw)

    text_lower = text.lower()
    noise_hits = sum(1 for kw in _NOISE_KEYWORDS if kw in text_lower)
    noise_ratio = noise_hits / max(len(_NOISE_KEYWORDS), 1)
    noise_free = max(0.0, 1.0 - noise_ratio * 2)

    paragraphs = [p for p in text.split('\n\n') if p.strip()]
    has_title = bool(re.search(r'^#\s+', text, re.MULTILINE))
    multi_para = len(paragraphs) > 3
    uniform = len(paragraphs) > 1 and (max(len(p) for p in paragraphs) / max(min(len(p) for p in paragraphs), 1)) < 10
    complete = (0.3 if has_title else 0.0) + (0.4 if multi_para else 0.0) + (0.3 if uniform else 0.0)

    html_tags = text.count('<')
    html_ratio = html_tags / max(total_chars, 1)
    html_clean = 1.0 if html_ratio < 0.01 else max(0.0, 1.0 - html_ratio * 10)

    overall = density * 0.30 + structure * 0.25 + noise_free * 0.20 + complete * 0.15 + html_clean * 0.10
    is_js = total_chars < 200 and bool(html) and any(marker in html for marker in JS_MARKERS)

    return QualityReport(
        overall=max(0.0, min(1.0, overall)),
        density=max(0.0, min(1.0, density)),
        structure=max(0.0, min(1.0, structure)),
        noise_free=max(0.0, min(1.0, noise_free)),
        complete=max(0.0, min(1.0, complete)),
        html_clean=max(0.0, min(1.0, html_clean)),
        is_js_rendered=is_js,
    )


def _quality_score(text: str) -> float:
    """Backward-compatible wrapper."""
    return _assess_quality(text).overall


def extract_content(html: str, url: str = "") -> ExtractedContent:
    """Extract main content from HTML as Markdown."""

    # Method 1: trafilatura (markdown mode)
    try:
        result = trafilatura.extract(html, url=url, include_links=True, favor_precision=True, output_format="markdown")
        if result and len(result.strip()) > 100:
            metadata = trafilatura.extract(html, url=url, output_format="json")
            title = ""
            if metadata:
                import json
                try:
                    meta = json.loads(metadata)
                    title = meta.get("title", "")
                except (json.JSONDecodeError, TypeError):
                    pass
            text = result.strip()
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=title or _fallback_title(html),
                text=text,
                method="trafilatura",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"trafilatura extraction failed: {e}")

    # Method 2: readability + markdownify
    try:
        doc = Document(html)
        title = doc.title()
        summary_html = doc.summary()
        from markdownify import markdownify as md_convert
        text = md_convert(summary_html, heading_style="ATX", strip=["img"]).strip()
        if text and len(text) > 50:
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=title,
                text=text,
                method="readability",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"readability extraction failed: {e}")

    # Method 3: BS4 cleanup + markdownify
    try:
        soup = BeautifulSoup(html, "lxml")
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        cleaned_html = str(soup)
        from markdownify import markdownify as md_convert
        text = md_convert(cleaned_html, heading_style="ATX", strip=["img"]).strip()
        if text:
            qreport = _assess_quality(text, html=html)
            return ExtractedContent(
                title=_fallback_title(html),
                text=text,
                method="beautifulsoup",
                success=True,
                quality_score=qreport.overall,
                quality_report=qreport,
            )
    except Exception as e:
        logger.debug(f"BeautifulSoup fallback failed: {e}")

    return ExtractedContent(
        title="",
        text="",
        method="failed",
        success=False,
        quality_score=0.0,
        quality_report=_assess_quality("", html=html),
    )


def _fallback_title(html: str) -> str:
    """Extract title from HTML."""
    try:
        soup = BeautifulSoup(html, "lxml")
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        h1 = soup.find("h1")
        if h1:
            return h1.get_text(strip=True)
    except Exception:
        pass
    return ""


def extract_preview(markdown: str, max_chars: int = 800) -> str:
    """Extract a preview from Markdown: title + headings + first paragraph per section."""
    if not markdown:
        return ""

    lines = markdown.split("\n")
    parts = []
    first_para_added = False
    current_len = 0

    for line in lines:
        if line.startswith("## ") and not line.startswith("### "):
            first_para_added = False
            if current_len + len(line) + 1 <= max_chars:
                parts.append(line)
                current_len += len(line) + 1
            else:
                break
        elif line.startswith("# ") and not parts:
            parts.append(line)
            current_len += len(line) + 1
        elif line.strip() and not first_para_added and not line.startswith("#"):
            if current_len + len(line) + 1 <= max_chars:
                parts.append(line)
                current_len += len(line) + 1
                first_para_added = True
            else:
                break

    return "\n".join(parts)
