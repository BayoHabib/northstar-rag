"""
Unit tests for application-layer retrieval policies.

These tests cover what was previously tested implicitly via domain entity
tests (is_sufficient, relevant_chunks). Moving them here is correct:
these are policy decisions, not domain invariants.
"""

import pytest
from domain.entities import Query, RetrievedChunk, RetrievedContext
from domain.value_objects import RelevanceScore
from application.policies import RetrievalPolicy, ContextSufficiencyEvaluator


def _ctx(scores: list[float]) -> RetrievedContext:
    query = Query(text="Test?")
    return RetrievedContext(
        query=query,
        chunks=[
            RetrievedChunk(
                content=f"chunk {i}",
                source_id=f"doc-{i}",
                relevance_score=RelevanceScore(s),
            )
            for i, s in enumerate(scores)
        ],
    )


class TestRetrievalPolicy:
    def test_defaults(self):
        p = RetrievalPolicy()
        assert p.min_relevance_score == 0.60
        assert p.min_sufficient_chunks == 1

    def test_invalid_score_below_zero(self):
        with pytest.raises(ValueError):
            RetrievalPolicy(min_relevance_score=-0.1)

    def test_invalid_score_above_one(self):
        with pytest.raises(ValueError):
            RetrievalPolicy(min_relevance_score=1.1)

    def test_invalid_chunks_zero(self):
        with pytest.raises(ValueError):
            RetrievalPolicy(min_sufficient_chunks=0)


class TestContextSufficiencyEvaluator:
    def test_sufficient_with_one_relevant_chunk(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy())
        assert ev.is_sufficient(_ctx([0.85, 0.20]))

    def test_insufficient_all_below_threshold(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.60))
        assert not ev.is_sufficient(_ctx([0.10, 0.25]))

    def test_insufficient_empty_context(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy())
        assert not ev.is_sufficient(_ctx([]))

    def test_custom_threshold(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.90))
        # 0.85 < 0.90 → not relevant; 0.95 >= 0.90 → relevant
        assert ev.is_sufficient(_ctx([0.85, 0.95]))
        assert not ev.is_sufficient(_ctx([0.85, 0.88]))

    def test_custom_min_chunks(self):
        ev = ContextSufficiencyEvaluator(
            RetrievalPolicy(min_relevance_score=0.60, min_sufficient_chunks=2)
        )
        assert not ev.is_sufficient(_ctx([0.85]))          # only 1 relevant
        assert ev.is_sufficient(_ctx([0.85, 0.90]))        # 2 relevant

    def test_relevant_chunks_excludes_below_threshold(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.60))
        relevant = ev.relevant_chunks(_ctx([0.80, 0.40, 0.70]))
        assert len(relevant) == 2
        assert all(float(c.relevance_score) >= 0.60 for c in relevant)

    def test_relevant_chunks_empty_when_none_qualify(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.60))
        assert ev.relevant_chunks(_ctx([0.10, 0.20])) == []

    def test_filtered_context_text_excludes_irrelevant(self):
        ev = ContextSufficiencyEvaluator(RetrievalPolicy(min_relevance_score=0.60))
        ctx = _ctx([0.80, 0.10])
        text = ev.filtered_context_text(ctx)
        assert "chunk 0" in text
        assert "chunk 1" not in text

    def test_policy_property_accessible(self):
        policy = RetrievalPolicy(min_relevance_score=0.75)
        ev = ContextSufficiencyEvaluator(policy)
        assert ev.policy.min_relevance_score == 0.75
