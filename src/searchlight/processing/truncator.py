"""Content truncation — limit content length for LLM context windows."""

from __future__ import annotations


def truncate_content(text: str, max_length: int = 10000) -> str:
    """Truncate content to max_length characters, preserving paragraph boundaries."""
    if len(text) <= max_length:
        return text

    truncated = text[:max_length]

    # Try to break at a paragraph boundary
    last_newline = truncated.rfind("\n\n")
    if last_newline > max_length * 0.5:
        truncated = truncated[:last_newline]

    total = len(text)
    return f"{truncated}\n\n...[truncated, {total} total characters]"
