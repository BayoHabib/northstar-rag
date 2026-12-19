"""
Unit tests for domain entities and value objects.

Refactor 5 impact:
- Tests for is_sufficient / relevant_chunks / is_above_threshold REMOVED
  (those are now policy tests in test_policies.py).
- as_text() and top_sources() now return ALL chunks — tests updated.
- RelevanceScore tests retain structural/invariant assertions only.
"""

import pytest

from domain.entities import (
    GeneratedAnswer,
    Query,
    RetrievedChunk,
    RetrievedContext,
    HumanFeedback,
)
from domain.value_objects import RelevanceScore, TokenCount, ModelIdentifier


class TestRelevanceScore:
    def test_valid_score(self):
        assert RelevanceScore(0.75).value == 0.75

    def test_boundary_values(self):
        assert RelevanceScore(0.0).value == 0.0
        assert RelevanceScore(1.0).value == 1.0

    def test_invalid_negative(self):
        with pytest.raises(ValueError, match="must be in \\[0, 1\\]"):
            RelevanceScore(-0.01)

    def test_invalid_above_one(self):
        with pytest.raises(ValueError, match="must be in \\[0, 1\\]"):
            RelevanceScore(1.001)

    def test_equality_by_value(self):
        assert RelevanceScore(0.5) == RelevanceScore(0.5)
        assert RelevanceScore(0.5) != RelevanceScore(0.6)

    def test_float_conversion(self):
        assert float(RelevanceScore(0.42)) == pytest.approx(0.42)


class TestQuery:
    def test_valid_query(self):
        q = Query(text="What is a transformer?")
        assert q.text == "What is a transformer?"
        assert q.id
        assert q.session_id is None

    def test_empty_query_raises(self):
        with pytest.raises(ValueError, match="must not be empty"):
            Query(text="")

    def test_whitespace_only_raises(self):
        with pytest.raises(ValueError, match="must not be empty"):
            Query(text="   ")

    def test_query_over_max_length_raises(self):
        with pytest.raises(ValueError, match="maximum length"):
            Query(text="x" * 2049)

    def test_two_queries_have_different_ids(self):
        assert Query(text="hello").id != Query(text="hello").id

    def test_immutability(self):
        q = Query(text="hello")
        with pytest.raises((AttributeError, TypeError)):
            q.text = "changed"  # type: ignore


class TestRetrievedContext:
    """
    as_text() and top_sources() now return ALL chunks.
    Filtering by relevance is a policy concern (ContextSufficiencyEvaluator).
    """

    def _make_context(self, scores):
        query = Query(text="Test?")
        chunks = [
            RetrievedChunk(
                content=f"Content {s}",
                source_id=f"doc-{i}",
                relevance_score=RelevanceScore(s),
            )
            for i, s in enumerate(scores)
        ]
        return RetrievedContext(query=query, chunks=chunks)

    def test_as_text_includes_all_chunks(self):
        ctx = self._make_context([0.90, 0.10])
        text = ctx.as_text()
        assert "Content 0.9" in text
        assert "Content 0.1" in text

    def test_top_sources_returns_all_source_ids(self):
        ctx = self._make_context([0.80, 0.20])
        sources = ctx.top_sources()
        assert set(sources) == {"doc-0", "doc-1"}

    def test_empty_context_as_text(self):
        ctx = RetrievedContext(query=Query(text="Q?"), chunks=[])
        assert ctx.as_text() == ""

    def test_top_sources_empty(self):
        ctx = RetrievedContext(query=Query(text="Q?"), chunks=[])
        assert ctx.top_sources() == []


class TestGeneratedAnswer:
    def test_metadata_defaults_to_empty_dict(self):
        query = Query(text="Q?")
        context = RetrievedContext(query=query, chunks=[])

        answer = GeneratedAnswer(
            text="A",
            query=query,
            context=context,
            model=ModelIdentifier(provider="openai", name="gpt-4o"),
            trace_id="trace-1",
        )

        assert answer.metadata == {}

    def test_metadata_can_store_profile_context(self):
        query = Query(text="Q?")
        context = RetrievedContext(query=query, chunks=[])

        answer = GeneratedAnswer(
            text="A",
            query=query,
            context=context,
            model=ModelIdentifier(provider="openai", name="gpt-4o"),
            trace_id="trace-1",
            metadata={"assistant_profile": "knowledge_assistant"},
        )

        assert answer.metadata["assistant_profile"] == "knowledge_assistant"


class TestHumanFeedback:
    def test_valid_feedback(self):
        fb = HumanFeedback(trace_id="trace-1", rating=4)
        assert fb.rating == 4

    def test_rating_too_low(self):
        with pytest.raises(ValueError, match="between 1 and 5"):
            HumanFeedback(trace_id="t", rating=0)

    def test_rating_too_high(self):
        with pytest.raises(ValueError, match="between 1 and 5"):
            HumanFeedback(trace_id="t", rating=6)
