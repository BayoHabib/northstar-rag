"""
Unit tests for the EvalOrchestrator.

Scorers are replaced with stubs.
Tests cover: concurrent scoring, partial scorer failure tolerance,
quality gate evaluation, result persistence.
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock

from evaluation.domain.eval_case import EvalCase, EvalScore, EvalResult
from evaluation.orchestrator import EvalOrchestrator
from infrastructure.evaluation.in_memory_eval_store import InMemoryEvalStore


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


def _make_case(trace_id: str = "trace-test") -> EvalCase:
    return EvalCase(
        trace_id=trace_id,
        question="What is the capital of France?",
        generated_answer="Paris is the capital of France.",
        retrieved_context="France is a country in Western Europe. Its capital is Paris.",
        reference_answer="Paris",
    )


def _make_scorer(metric_name: str, value: float):
    scorer = MagicMock()
    scorer.metric_name = metric_name
    scorer.score = AsyncMock(
        return_value=EvalScore(
            metric_name=metric_name,
            value=value,
            explanation=f"Test score for {metric_name}",
            scorer_id="test",
        )
    )
    return scorer


# ---------------------------------------------------------------------------
# Core orchestration
# ---------------------------------------------------------------------------


class TestEvalOrchestratorScoring:
    @pytest.mark.asyncio
    async def test_runs_all_scorers_and_collects_results(self):
        faithfulness_scorer = _make_scorer("faithfulness", 0.90)
        relevance_scorer = _make_scorer("answer_relevance", 0.80)
        eval_store = InMemoryEvalStore()

        orchestrator = EvalOrchestrator(
            scorers=[faithfulness_scorer, relevance_scorer],
            eval_store=eval_store,
        )

        result = await orchestrator.evaluate(_make_case())

        assert "faithfulness" in result.scores
        assert "answer_relevance" in result.scores
        assert result.scores["faithfulness"].value == pytest.approx(0.90)
        assert result.scores["answer_relevance"].value == pytest.approx(0.80)

    @pytest.mark.asyncio
    async def test_result_is_persisted_to_eval_store(self):
        scorer = _make_scorer("faithfulness", 0.85)
        eval_store = InMemoryEvalStore()

        orchestrator = EvalOrchestrator(scorers=[scorer], eval_store=eval_store)
        result = await orchestrator.evaluate(_make_case("trace-persist"))

        assert eval_store.result_count == 1
        loaded = await eval_store.load_result(result.id)
        assert loaded is not None
        assert loaded.case.trace_id == "trace-persist"

    @pytest.mark.asyncio
    async def test_no_scorers_produces_empty_result(self):
        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(scorers=[], eval_store=eval_store)

        result = await orchestrator.evaluate(_make_case())
        assert result.scores == {}

    @pytest.mark.asyncio
    async def test_result_carries_eval_case(self):
        scorer = _make_scorer("faithfulness", 0.70)
        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(scorers=[scorer], eval_store=eval_store)

        case = _make_case("trace-case-check")
        result = await orchestrator.evaluate(case)

        assert result.case.trace_id == "trace-case-check"
        assert result.case.question == case.question


# ---------------------------------------------------------------------------
# Fault tolerance — a failing scorer must not kill the whole eval
# ---------------------------------------------------------------------------


class TestEvalOrchestratorFaultTolerance:
    @pytest.mark.asyncio
    async def test_failing_scorer_does_not_abort_others(self):
        good_scorer = _make_scorer("answer_relevance", 0.75)

        bad_scorer = MagicMock()
        bad_scorer.metric_name = "faithfulness"
        bad_scorer.score = AsyncMock(side_effect=RuntimeError("Scorer exploded"))

        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(
            scorers=[bad_scorer, good_scorer],
            eval_store=eval_store,
        )

        result = await orchestrator.evaluate(_make_case())

        # The good scorer's result must still be present
        assert "answer_relevance" in result.scores
        assert result.scores["answer_relevance"].value == pytest.approx(0.75)

        # The bad scorer's metric is absent (not a zero — absence is honest)
        assert "faithfulness" not in result.scores

    @pytest.mark.asyncio
    async def test_all_scorers_fail_produces_empty_scores(self):
        bad_scorer_1 = MagicMock()
        bad_scorer_1.metric_name = "faithfulness"
        bad_scorer_1.score = AsyncMock(side_effect=RuntimeError("fail"))

        bad_scorer_2 = MagicMock()
        bad_scorer_2.metric_name = "answer_relevance"
        bad_scorer_2.score = AsyncMock(side_effect=ValueError("also fail"))

        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(
            scorers=[bad_scorer_1, bad_scorer_2],
            eval_store=eval_store,
        )

        result = await orchestrator.evaluate(_make_case())
        assert result.scores == {}


# ---------------------------------------------------------------------------
# Quality gate
# ---------------------------------------------------------------------------


class TestQualityGate:
    @pytest.mark.asyncio
    async def test_passes_when_all_metrics_above_threshold(self):
        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(
            scorers=[
                _make_scorer("faithfulness", 0.80),
                _make_scorer("answer_relevance", 0.70),
            ],
            eval_store=eval_store,
            quality_thresholds={"faithfulness": 0.70, "answer_relevance": 0.65},
        )

        result = await orchestrator.evaluate(_make_case())
        assert result.passed_quality_gate({"faithfulness": 0.70, "answer_relevance": 0.65})

    @pytest.mark.asyncio
    async def test_fails_when_one_metric_below_threshold(self):
        eval_store = InMemoryEvalStore()
        orchestrator = EvalOrchestrator(
            scorers=[
                _make_scorer("faithfulness", 0.50),   # below 0.70 threshold
                _make_scorer("answer_relevance", 0.80),
            ],
            eval_store=eval_store,
        )

        result = await orchestrator.evaluate(_make_case())
        assert not result.passed_quality_gate({"faithfulness": 0.70, "answer_relevance": 0.65})

    def test_quality_gate_with_missing_metric_fails(self):
        result = EvalResult(
            case=_make_case(),
            scores={
                "faithfulness": EvalScore("faithfulness", 0.90, scorer_id="test"),
                # answer_relevance is missing
            }
        )
        assert not result.passed_quality_gate(
            {"faithfulness": 0.70, "answer_relevance": 0.65}
        )

    def test_empty_thresholds_always_pass(self):
        result = EvalResult(
            case=_make_case(),
            scores={"faithfulness": EvalScore("faithfulness", 0.10, scorer_id="test")},
        )
        assert result.passed_quality_gate({})


# ---------------------------------------------------------------------------
# EvalResult helpers
# ---------------------------------------------------------------------------


class TestEvalResult:
    def test_as_flat_dict_contains_scores(self):
        result = EvalResult(
            case=_make_case("trace-flat"),
            scores={
                "faithfulness": EvalScore("faithfulness", 0.88, scorer_id="test"),
                "answer_relevance": EvalScore("answer_relevance", 0.72, scorer_id="test"),
            },
        )
        flat = result.as_flat_dict()
        assert flat["trace_id"] == "trace-flat"
        assert flat["score_faithfulness"] == pytest.approx(0.88)
        assert flat["score_answer_relevance"] == pytest.approx(0.72)

    def test_score_returns_none_for_missing_metric(self):
        result = EvalResult(case=_make_case(), scores={})
        assert result.score("faithfulness") is None
