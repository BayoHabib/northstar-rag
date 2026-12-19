"""
Evaluation use cases.

BatchEvaluationUseCase — UC-08: run eval against a stored dataset.
OnlineEvalEventHandler — subscribes to QuestionAnswered, loads full trace,
                         builds EvalCase from real persisted data.

Refactor 2 — Lightweight event, rich trace:
  OnlineEvalEventHandler now injects TraceStorePort.
  It loads the full GeneratedAnswer (including context.as_text()) from the
  trace store using trace_id — not from event fields.
  This means faithfulness scorers receive the actual retrieved context
  the model saw, not an empty string or a reconstruction.

Failure isolation:
  - Store load failure → logged, eval skipped, no exception propagated.
  - Scorer failure → already handled by EvalOrchestrator.
  - Neither failure affects the user-facing answer path.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Awaitable, Callable, Optional

from evaluation.domain.eval_case import BatchEvalJob, EvalCase, EvalDataset
from evaluation.orchestrator import EvalOrchestrator
from evaluation.ports.scorer import DatasetStorePort, EvalStorePort

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# UC-08: BatchEvaluation
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class BatchEvalRequest:
    dataset_id: str
    max_concurrency: int = 4
    sample_size: Optional[int] = None


@dataclass(frozen=True)
class BatchEvalResponse:
    job_id: str
    dataset_name: str
    total_cases: int
    completed: int
    failed: int
    average_scores: dict[str, float]
    passed_quality_gate: bool


class BatchEvaluationUseCase:
    def __init__(
        self,
        orchestrator: EvalOrchestrator,
        dataset_store: DatasetStorePort,
        eval_store: EvalStorePort,
        quality_thresholds: dict[str, float] | None = None,
        generate_answer_fn: Callable[..., Awaitable[tuple[str, str]]] | None = None,
    ) -> None:
        self._orchestrator = orchestrator
        self._dataset_store = dataset_store
        self._eval_store = eval_store
        self._thresholds = quality_thresholds or {}
        # Optional: async fn(EvalCase) -> (answer_text, retrieved_context_text)
        # Called when a dataset case has an empty generated_answer.
        # If the returned context_text is empty, the original case.retrieved_context is kept.
        self._generate_answer_fn = generate_answer_fn

    async def execute(self, request: BatchEvalRequest) -> BatchEvalResponse:
        import asyncio

        dataset = await self._dataset_store.load(request.dataset_id)
        if dataset is None:
            raise ValueError(f"Dataset not found: {request.dataset_id}")

        if request.sample_size:
            dataset = dataset.sample(request.sample_size)

        job = BatchEvalJob(
            dataset_id=dataset.id,
            dataset_name=dataset.name,
            total_cases=len(dataset),
        )
        await self._eval_store.save_job(job)

        semaphore = asyncio.Semaphore(request.max_concurrency)

        async def eval_one(case: EvalCase) -> bool:
            async with semaphore:
                try:
                    # If the dataset has no generated answer, call the live RAG pipeline.
                    if not case.generated_answer.strip() and self._generate_answer_fn:
                        answer_text, context_text = await self._generate_answer_fn(case)
                        from dataclasses import replace as _replace
                        case = _replace(
                            case,
                            generated_answer=answer_text,
                            # Preserve the dataset's context when the generator didn't replace it.
                            retrieved_context=context_text or case.retrieved_context,
                        )
                    result = await self._orchestrator.evaluate(case)
                    job.results.append(result)
                    job.completed_cases += 1
                    return True
                except Exception as exc:
                    logger.error("Eval failed for case %s: %s", case.id, exc)
                    job.failed_cases += 1
                    return False

        await asyncio.gather(*[eval_one(case) for case in dataset.cases])

        from datetime import datetime, timezone
        job.finished_at = datetime.now(timezone.utc)
        await self._eval_store.save_job(job)

        all_passed = all(
            r.passed_quality_gate(self._thresholds) for r in job.results
        )

        avg_scores = {}
        for metric in self._thresholds:
            avg = job.average_score(metric)
            if avg is not None:
                avg_scores[metric] = round(avg, 4)

        return BatchEvalResponse(
            job_id=job.id,
            dataset_name=job.dataset_name,
            total_cases=job.total_cases,
            completed=job.completed_cases,
            failed=job.failed_cases,
            average_scores=avg_scores,
            passed_quality_gate=all_passed,
        )


# ---------------------------------------------------------------------------
# Online eval event handler — loads full trace as source of truth
# ---------------------------------------------------------------------------

class OnlineEvalEventHandler:
    """
    Subscribes to QuestionAnswered and triggers online evaluation.

    Loads the full GeneratedAnswer from TraceStorePort using trace_id.
    Builds EvalCase from real persisted data:
      - question:          answer.query.text
      - generated_answer:  answer.text
      - retrieved_context: answer.context.as_text()  ← real context the LLM saw
      - source_ids:        answer.context.top_sources()
      - metadata:          model, session_id, token counts

    This makes faithfulness evaluation valid — the scorer receives the
    actual context string, not an empty string or event field reconstruction.

    Failure handling:
      - TraceNotFoundError: logged as error, eval skipped. This should not
        happen in normal operation if streaming symmetry is in place (Refactor 3).
      - Other store errors: logged, eval skipped.
      - Orchestrator errors: already handled inside EvalOrchestrator.
      - None of these propagate to the caller.
    """

    def __init__(
        self,
        orchestrator: EvalOrchestrator,
        trace_store,           # TraceStorePort — imported inline to avoid circular import
    ) -> None:
        self._orchestrator = orchestrator
        self._trace_store = trace_store

    async def handle(self, event) -> None:
        from domain.events import QuestionAnswered
        from domain.exceptions import TraceNotFoundError

        if not isinstance(event, QuestionAnswered):
            return

        # Load the authoritative trace — single source of truth.
        try:
            answer = await self._trace_store.load(event.trace_id)
        except TraceNotFoundError:
            logger.error(
                "OnlineEval: trace not found, skipping | trace_id=%s",
                event.trace_id,
            )
            return
        except Exception as exc:
            logger.error(
                "OnlineEval: failed to load trace | trace_id=%s error=%s",
                event.trace_id, exc,
            )
            return

        # Build EvalCase from the full, persisted answer.
        case = EvalCase(
            trace_id=answer.trace_id,
            question=answer.query.text,
            generated_answer=answer.text,
            retrieved_context=answer.context.as_text(),   # real context the LLM saw
            source_ids=answer.context.top_sources(),
            metadata={
                **answer.metadata,
                "model": str(answer.model),
                "session_id": answer.query.session_id,
                "prompt_tokens": (
                    answer.prompt_tokens.value if answer.prompt_tokens else None
                ),
                "completion_tokens": (
                    answer.completion_tokens.value if answer.completion_tokens else None
                ),
            },
        )

        try:
            result = await self._orchestrator.evaluate(case)
            logger.info(
                "OnlineEval complete | trace_id=%s scores=%s",
                event.trace_id,
                {k: round(v.value, 3) for k, v in result.scores.items()},
            )
        except Exception as exc:
            logger.error(
                "OnlineEval: orchestrator failed | trace_id=%s error=%s",
                event.trace_id, exc,
            )
