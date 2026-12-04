"""Tests for chunking and extractive answers with evidence (F3)."""

import pytest

from searchlight.processing.evidence import (
    chunk_text,
    extractive_answer,
    score_text,
    select_evidence,
)


class TestChunking:
    def test_offsets_map_back_to_the_source(self):
        text = "First paragraph about asyncio.\n\nSecond paragraph about tasks.\n\nThird one."
        chunks = chunk_text(text, max_chars=40, overlap=5)
        assert chunks
        for chunk in chunks:
            assert text[chunk.start:chunk.end] == chunk.text

    def test_small_text_is_one_chunk(self):
        text = "only one short paragraph"
        chunks = chunk_text(text)
        assert len(chunks) == 1
        assert chunks[0].start == 0
        assert chunks[0].end == len(text)

    def test_long_text_produces_overlapping_chunks(self):
        text = "".join(f"Sentence number {index} about python asyncio. " for index in range(80))
        chunks = chunk_text(text, max_chars=400, overlap=80)
        assert len(chunks) > 1
        assert chunks[0].start == 0
        assert chunks[-1].end == len(text)
        assert chunks[1].start < chunks[0].end

    def test_invalid_parameters_raise(self):
        with pytest.raises(ValueError):
            chunk_text("x", max_chars=0)
        with pytest.raises(ValueError):
            chunk_text("x", max_chars=100, overlap=100)


class TestScoringAndEvidence:
    def test_score_prefers_matching_passage(self):
        query = "python asyncio documentation"
        assert score_text(query, "Official asyncio documentation for Python") > 0
        assert score_text(query, "A recipe for sourdough bread") == 0

    def test_select_evidence_returns_only_matches(self):
        chunks = chunk_text(
            "Sourdough needs time and warmth.\n\n"
            "The asyncio documentation explains event loops in Python.\n\n"
            "Gardening tips for spring.",
            max_chars=200,
        )
        evidence = select_evidence("asyncio documentation python", chunks, url="https://docs.example/a")
        assert evidence
        assert "asyncio" in evidence[0].text.lower()
        assert all(item.score > 0 for item in evidence)
        assert all(item.url == "https://docs.example/a" for item in evidence)


class TestExtractiveAnswer:
    def test_answer_comes_from_source_with_valid_citations(self):
        text = (
            "Intro paragraph without the answer.\n\n"
            "Asyncio uses an event loop to schedule coroutines in Python.\n\n"
            "Unrelated closing notes."
        )
        result = extractive_answer("how does asyncio event loop work", [("https://docs.example/a", text)])
        assert result["answer"]
        assert "event loop" in result["answer"].lower()
        assert result["citations"]
        for citation in result["citations"]:
            assert citation["url"] == "https://docs.example/a"
            assert text[citation["start"]:citation["end"]].strip() == citation["sentence"]

    def test_no_match_produces_no_answer(self):
        result = extractive_answer(
            "quantum chromodynamics lattice",
            [("https://example.com/a", "Sourdough bread needs time and warmth.")],
        )
        assert result["answer"] == ""
        assert result["citations"] == []
        assert result["sentences_considered"] == 0

    def test_empty_documents_are_safe(self):
        result = extractive_answer("anything", [("https://example.com/a", "")])
        assert result["answer"] == ""
        assert result["citations"] == []
