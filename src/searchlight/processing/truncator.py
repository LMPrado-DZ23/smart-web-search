"""Content truncation — limit content length with quality annotation."""

from __future__ import annotations

import re


def truncate_content(text: str, max_length: int = 10000) -> str:
    """Truncate content to max_length characters, preserving paragraph boundaries.

    Appends a retention percentage annotation when truncated.
    """
    if len(text) <= max_length:
        return text

    truncated = text[:max_length]

    last_newline = truncated.rfind("\n\n")
    if last_newline > max_length * 0.5:
        truncated = truncated[:last_newline]

    total = len(text)
    retained_pct = int(len(truncated) / total * 100)
    return f"{truncated}\n\n> [Truncated: {total} -> {len(truncated)} chars, {retained_pct}% retained]"


def truncate_markdown(text: str, max_length: int = 10000) -> tuple[str, dict]:
    """Truncate Markdown content at section boundaries.

    Returns (truncated_text, metadata_dict).
    Metadata: truncated, sections_total, sections_retained, chars_retained.
    """
    meta = {"truncated": False, "sections_total": 0, "sections_retained": 0, "chars_retained": len(text)}

    if len(text) <= max_length:
        return text, meta

    # Split into sections by ## headings (not ###)
    section_pattern = re.compile(r'^(?=## (?!#))', re.MULTILINE)
    parts = section_pattern.split(text)

    if len(parts) <= 1:
        return _truncate_by_paragraphs(text, max_length, meta)

    preamble = parts[0].strip()
    sections = []
    for part in parts[1:]:
        stripped = part.strip()
        if stripped:
            sections.append(stripped)

    meta["sections_total"] = len(sections)

    result_parts = []
    if preamble:
        result_parts.append(preamble)

    retained = 0
    current_len = len(preamble) + (2 if preamble else 0)

    for section in sections:
        added_len = len(section) + 2
        if current_len + added_len > max_length and result_parts:
            break
        result_parts.append(section)
        current_len += added_len
        retained += 1

    meta["sections_retained"] = retained
    meta["truncated"] = retained < len(sections)

    if not result_parts:
        return _truncate_by_paragraphs(text, max_length, meta)

    result = "\n\n".join(result_parts)

    # If even a single section exceeds max_length, truncate it
    if len(result) > max_length:
        return _truncate_by_paragraphs(text, max_length, meta)

    total = len(text)
    omitted = total - len(result)
    omitted_sections = meta["sections_total"] - meta["sections_retained"]
    result += f"\n\n> [Truncated at section boundary: {omitted_sections} section(s) omitted ({omitted} chars). Use higher max_length to read more.]"
    meta["chars_retained"] = len(result)

    return result, meta


def _truncate_by_paragraphs(text: str, max_length: int, meta: dict) -> tuple[str, dict]:
    """Fallback truncation by paragraph boundaries."""
    paragraphs = text.split("\n\n")
    result_parts = []
    current_len = 0

    for para in paragraphs:
        if current_len + len(para) + 2 > max_length and result_parts:
            break
        result_parts.append(para)
        current_len += len(para) + 2

    result = "\n\n".join(result_parts)
    total = len(text)
    meta["truncated"] = len(result) < total
    meta["sections_total"] = len(paragraphs)
    meta["sections_retained"] = len(result_parts)
    meta["chars_retained"] = len(result)

    if meta["truncated"]:
        retained_pct = int(len(result) / total * 100)
        result += f"\n\n> [Truncated: {total} -> {len(result)} chars, {retained_pct}% retained]"

    return result, meta
