"""Content extractor — extract main text from HTML using trafilatura + readability."""

from __future__ import annotations

import logging
from dataclasses import dataclass

import trafilatura
from bs4 import BeautifulSoup
from readability import Document

logger = logging.getLogger("searchlight.reader.extractor")


@dataclass
class ExtractedContent:
    title: str
    text: str
    method: str  # which extractor was used
    success: bool = True


def extract_content(html: str, url: str = "") -> ExtractedContent:
    """Extract main content from HTML. Tries trafilatura first, falls back to readability + BS4."""

    # Method 1: trafilatura (best for articles, blogs, docs)
    try:
        result = trafilatura.extract(html, url=url, include_links=True, favor_precision=True)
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
            return ExtractedContent(
                title=title or _fallback_title(html),
                text=result.strip(),
                method="trafilatura",
                success=True,
            )
    except Exception as e:
        logger.debug(f"trafilatura extraction failed: {e}")

    # Method 2: readability + BeautifulSoup
    try:
        doc = Document(html)
        title = doc.title()
        summary_html = doc.summary()
        soup = BeautifulSoup(summary_html, "lxml")
        text = soup.get_text(separator="\n", strip=True)
        if text and len(text.strip()) > 50:
            return ExtractedContent(
                title=title,
                text=text.strip(),
                method="readability",
                success=True,
            )
    except Exception as e:
        logger.debug(f"readability extraction failed: {e}")

    # Method 3: Plain BeautifulSoup fallback — strip tags
    try:
        soup = BeautifulSoup(html, "lxml")
        # Remove script, style, nav, footer, header
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        text = soup.get_text(separator="\n", strip=True)
        # Collapse multiple blank lines
        lines = [line for line in text.splitlines() if line.strip()]
        text = "\n".join(lines)
        if text:
            return ExtractedContent(
                title=_fallback_title(html),
                text=text.strip(),
                method="beautifulsoup",
                success=True,
            )
    except Exception as e:
        logger.debug(f"BeautifulSoup fallback failed: {e}")

    return ExtractedContent(
        title="",
        text="",
        method="none",
        success=False,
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
