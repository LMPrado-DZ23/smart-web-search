"""Chunking and extractive answers with verifiable evidence (F3).

The answer is assembled only from text that exists in the fetched documents:
each sentence carries the URL and the character range it came from. If nothing
matches the query, the answer is empty — the module never invents content.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

DEFAULT_CHUNK_CHARS = 800
DEFAULT_OVERLAP = 100
DEFAULT_TOP_K = 3
DEFAULT_MAX_SENTENCES = 3

STOPWORDS = frozenset(
    {
        "a",
        "as",
        "o",
        "os",
        "de",
        "da",
        "do",
        "das",
        "dos",
        "e",
        "em",
        "para",
        "por",
        "um",
        "uma",
        "the",
        "and",
        "or",
        "of",
        "to",
        "in",
        "for",
        "on",
        "is",
        "are",
        "what",
        "how",
    }
)

_WORD_RE = re.compile(r"[\w\u00C0-\uFFFF]+")
_SENTENCE_RE = re.compile(r"[^.!?\n]+[.!?]?")


@dataclass(frozen=True)
class Chunk:
    """A slice of a document; ``text == document[start:end]``."""

    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Evidence:
    """A chunk selected for a query, with its source and score."""

    url: str
    text: str
    start: int
    end: int
    score: float


def _terms(text: str) -> set[str]:
    return {
        token.lower()
        for token in _WORD_RE.findall(text)
        if len(token) > 2 and token.lower() not in STOPWORDS
    }


def chunk_text(
    text: str,
    *,
    max_chars: int = DEFAULT_CHUNK_CHARS,
    overlap: int = DEFAULT_OVERLAP,
) -> list[Chunk]:
    """Split *text* into overlapping chunks that preserve exact offsets."""
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if overlap < 0 or overlap >= max_chars:
        raise ValueError("overlap must be in [0, max_chars)")
    text = text or ""
    total = len(text)
    chunks: list[Chunk] = []
    start = 0
    while start < total:
        end = min(start + max_chars, total)
        if end < total:
            window = text[start:end]
            break_at = window.rfind("\n\n")
            if break_at >= max_chars // 2:
                end = start + break_at
        piece = text[start:end]
        if piece.strip():
            chunks.append(Chunk(text=piece, start=start, end=end))
        if end >= total:
            break
        start = max(end - overlap, start + 1)
    return chunks


def score_text(query: str, text: str) -> float:
    """Score a passage by query-term overlap plus an exact-phrase bonus."""
    query_terms = _terms(query)
    if not query_terms:
        return 0.0
    passage_terms = _terms(text)
    overlap = len(query_terms & passage_terms) / len(query_terms)
    phrase = 0.5 if query.strip().lower() in text.lower() else 0.0
    return round(overlap + phrase, 4)


def select_evidence(
    query: str,
    chunks: list[Chunk],
    *,
    url: str,
    top_k: int = DEFAULT_TOP_K,
) -> list[Evidence]:
    """Return the best-scoring chunks for *query*, ignoring zero-score ones."""
    scored = [
        Evidence(url=url, text=chunk.text, start=chunk.start, end=chunk.end, score=score_text(query, chunk.text))
        for chunk in chunks
    ]
    scored = [item for item in scored if item.score > 0]
    scored.sort(key=lambda item: (-item.score, item.start))
    return scored[:top_k]


def _sentences(chunk: Chunk) -> list[tuple[str, int, int]]:
    sentences = []
    for match in _SENTENCE_RE.finditer(chunk.text):
        text = match.group(0).strip()
        if len(text) < 20:
            continue
        sentences.append((text, chunk.start + match.start(), chunk.start + match.end()))
    return sentences


def extractive_answer(
    query: str,
    documents: list[tuple[str, str]],
    *,
    max_sentences: int = DEFAULT_MAX_SENTENCES,
    top_k: int = DEFAULT_TOP_K,
    max_chars_per_doc: int = 20000,
) -> dict:
    """Build an extractive answer from fetched documents, with citations.

    ``documents`` is an ordered list of ``(url, text)`` pairs. The result is
    empty when no sentence matches the query; nothing is synthesized.
    """
    candidates: list[tuple[float, str, str, int, int]] = []
    for url, text in documents:
        chunks = chunk_text((text or "")[:max_chars_per_doc])
        for evidence in select_evidence(query, chunks, url=url, top_k=top_k):
            for sentence, start, end in _sentences(Chunk(evidence.text, evidence.start, evidence.end)):
                sentence_score = score_text(query, sentence)
                if sentence_score > 0:
                    candidates.append((sentence_score, url, sentence, start, end))

    candidates.sort(key=lambda item: (-item[0], item[1], item[3]))
    selected = candidates[:max_sentences]
    return {
        "query": query,
        "answer": " ".join(item[2] for item in selected),
        "citations": [
            {"url": url, "start": start, "end": end, "sentence": sentence}
            for _score, url, sentence, start, end in selected
        ],
        "sentences_considered": len(candidates),
    }
