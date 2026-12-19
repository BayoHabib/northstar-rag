from __future__ import annotations

from unittest.mock import AsyncMock, call

import pytest

from evaluation.batch_eval import BatchEvalRequest, BatchEvaluationUseCase
from evaluation.domain.eval_case import EvalCase, EvalDataset, EvalResult, EvalScore
from infrastructure.evaluation.in_memory_eval_store import InMemoryEvalStore


def _make_case(
    trace_id: str,
    generated_answer: str = "Existing answer",
    retrieved_context: str = "Stored context",
) -> EvalCase:
    return EvalCase(
        trace_id=trace_id,
        question=f"Question for {trace_id}?",
        generated_answer=generated_answer,
        retrieved_context=retrieved_context,
        reference_answer="Reference",
        source_ids=[f"src-{trace_id}"],
    )


def _make_result(case: EvalCase, faithfulness: float = 0.9) -> EvalResult:
    return EvalResult(
        case=case,
        scores={
            "faithfulness": EvalScore(
                metric_name="faithfulness",
                value=faithfulness,
                scorer_id="stub",
            )
        },
    )


class TestBatchEvaluationUseCase:
    @pytest.mark.asyncio
    async def test_raises_when_dataset_missing(self):
        dataset_store = AsyncMock()
        dataset_store.load.return_value = None

        use_case = BatchEvaluationUseCase(
            orchestrator=AsyncMock(),
            dataset_store=dataset_store,
            eval_store=AsyncMock(),
        )

        with pytest.raises(ValueError, match="Dataset not found: missing-dataset"):
            await use_case.execute(BatchEvalRequest(dataset_id="missing-dataset"))

    @pytest.mark.asyncio
    async def test_returns_aggregated_response_and_persists_job_lifecycle(self):
        cases = [_make_case("trace-1"), _make_case("trace-2")]
        dataset = EvalDataset(id="golden-v1", name="Golden", cases=cases)
        dataset_store = AsyncMock()
        dataset_store.load.return_value = dataset

        eval_store = InMemoryEvalStore()
        orchestrator = AsyncMock()
        orchestrator.evaluate.side_effect = [
            _make_result(cases[0], faithfulness=0.8),
            _make_result(cases[1], faithfulness=1.0),
        ]

        use_case = BatchEvaluationUseCase(
            orchestrator=orchestrator,
            dataset_store=dataset_store,
            eval_store=eval_store,
            quality_thresholds={"faithfulness": 0.7},
        )

        response = await use_case.execute(BatchEvalRequest(dataset_id="golden-v1"))

        assert response.dataset_name == "Golden"
        assert response.total_cases == 2
        assert response.completed == 2
        assert response.failed == 0
        assert response.average_scores == {"faithfulness": 0.9}
        assert response.passed_quality_gate is True

        saved_job = await eval_store.load_job(response.job_id)
        assert saved_job is not None
        assert saved_job.completed_cases == 2
        assert saved_job.failed_cases == 0
        assert saved_job.finished_at is not None
        assert len(saved_job.results) == 2

    @pytest.mark.asyncio
    async def test_calls_generation_only_for_empty_answers_and_preserves_existing_context_when_none_returned(self):
        empty_case = _make_case("trace-empty", generated_answer="", retrieved_context="Dataset context")
        prefilled_case = _make_case("trace-prefilled", generated_answer="Already there")
        dataset = EvalDataset(id="golden-v1", name="Golden", cases=[empty_case, prefilled_case])
        dataset_store = AsyncMock(load=AsyncMock(return_value=dataset))

        eval_store = InMemoryEvalStore()
        generated_cases: list[EvalCase] = []

        async def generate_answer(case: EvalCase) -> tuple[str, str]:
            assert case.trace_id == "trace-empty"
            return "Generated answer", ""

        async def evaluate(case: EvalCase) -> EvalResult:
            generated_cases.append(case)
            return _make_result(case, faithfulness=0.95)

        orchestrator = AsyncMock()
        orchestrator.evaluate.side_effect = evaluate

        use_case = BatchEvaluationUseCase(
            orchestrator=orchestrator,
            dataset_store=dataset_store,
            eval_store=eval_store,
            generate_answer_fn=generate_answer,
        )

        response = await use_case.execute(BatchEvalRequest(dataset_id="golden-v1"))

        assert response.completed == 2
        assert len(generated_cases) == 2
        assert generated_cases[0].generated_answer == "Generated answer"
        assert generated_cases[0].retrieved_context == "Dataset context"
        assert generated_cases[1].generated_answer == "Already there"

    @pytest.mark.asyncio
    async def test_sample_size_limits_dataset_before_evaluation(self):
        cases = [_make_case("trace-1"), _make_case("trace-2"), _make_case("trace-3")]
        dataset = EvalDataset(id="golden-v1", name="Golden", cases=cases)
        dataset_store = AsyncMock(load=AsyncMock(return_value=dataset))
        eval_store = InMemoryEvalStore()
        orchestrator = AsyncMock()
        orchestrator.evaluate.side_effect = lambda case: _make_result(case, 0.88)

        use_case = BatchEvaluationUseCase(
            orchestrator=orchestrator,
            dataset_store=dataset_store,
            eval_store=eval_store,
        )

        response = await use_case.execute(
            BatchEvalRequest(dataset_id="golden-v1", sample_size=2)
        )

        assert response.total_cases == 2
        assert response.completed == 2
        assert orchestrator.evaluate.await_count == 2

    @pytest.mark.asyncio
    async def test_counts_failures_without_aborting_remaining_cases(self):
        cases = [_make_case("trace-1"), _make_case("trace-2"), _make_case("trace-3")]
        dataset = EvalDataset(id="golden-v1", name="Golden", cases=cases)
        dataset_store = AsyncMock(load=AsyncMock(return_value=dataset))
        eval_store = InMemoryEvalStore()

        async def evaluate(case: EvalCase) -> EvalResult:
            if case.trace_id == "trace-2":
                raise RuntimeError("scorer exploded")
            return _make_result(case, 0.91)

        orchestrator = AsyncMock()
        orchestrator.evaluate.side_effect = evaluate

        use_case = BatchEvaluationUseCase(
            orchestrator=orchestrator,
            dataset_store=dataset_store,
            eval_store=eval_store,
            quality_thresholds={"faithfulness": 0.7},
        )

        response = await use_case.execute(BatchEvalRequest(dataset_id="golden-v1"))

        assert response.completed == 2
        assert response.failed == 1
        assert response.passed_quality_gate is True
