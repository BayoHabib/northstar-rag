"""
InMemoryEvalStore — development/test implementation of EvalStorePort.

Stores EvalResult and BatchEvalJob objects in memory.
Production uses a persistent backend (PostgreSQL, MLflow, Phoenix).
"""

from __future__ import annotations

import logging

from evaluation.domain.eval_case import BatchEvalJob, EvalResult

logger = logging.getLogger(__name__)


class InMemoryEvalStore:
    """Satisfies EvalStorePort structurally (Protocol)."""

    def __init__(self) -> None:
        self._results: dict[str, EvalResult] = {}
        self._results_by_trace: dict[str, list[str]] = {}  # trace_id → [result_id]
        self._jobs: dict[str, BatchEvalJob] = {}

    async def save_result(self, result: EvalResult) -> None:
        self._results[result.id] = result
        self._results_by_trace.setdefault(result.case.trace_id, []).append(result.id)
        logger.debug(
            "EvalStore: saved result_id=%s trace_id=%s scores=%s",
            result.id,
            result.case.trace_id,
            {k: round(v.value, 3) for k, v in result.scores.items()},
        )

    async def load_result(self, eval_result_id: str) -> EvalResult | None:
        return self._results.get(eval_result_id)

    async def list_results_for_trace(self, trace_id: str) -> list[EvalResult]:
        ids = self._results_by_trace.get(trace_id, [])
        return [self._results[rid] for rid in ids if rid in self._results]

    async def save_job(self, job: BatchEvalJob) -> None:
        self._jobs[job.id] = job
        logger.debug(
            "EvalStore: saved job_id=%s dataset=%s completed=%d/%d",
            job.id, job.dataset_name, job.completed_cases, job.total_cases,
        )

    async def load_job(self, job_id: str) -> BatchEvalJob | None:
        return self._jobs.get(job_id)

    @property
    def result_count(self) -> int:
        return len(self._results)
