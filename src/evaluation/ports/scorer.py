"""
Evaluation ports.

ScorerPort: the stable contract for any scoring backend.
            One port, many implementations: Phoenix, Ragas, LLM-as-judge,
            heuristic, keyword-match — all implement the same interface.

EvalStorePort: persists and retrieves eval results.
               Separate from TraceStorePort because eval results have
               a different lifecycle and query pattern than answer traces.

DatasetStorePort: loads and saves curated eval datasets.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from evaluation.domain.eval_case import (
    BatchEvalJob,
    EvalCase,
    EvalDataset,
    EvalResult,
    EvalScore,
)


@runtime_checkable
class ScorerPort(Protocol):
    """
    Scores a single EvalCase on a single metric.

    One scorer = one metric. Compose multiple scorers in EvalOrchestrator.
    This keeps scorer implementations focused and independently testable.

    Implementations live in infrastructure/evaluation/.
    Never let Phoenix, Ragas, or LangSmith imports escape that directory.
    """

    @property
    def metric_name(self) -> str:
        """The metric this scorer computes. Must be stable (used as dict key)."""
        ...

    async def score(self, case: EvalCase) -> EvalScore: ...


@runtime_checkable
class EvalStorePort(Protocol):
    """
    Persists evaluation results.

    Can be backed by PostgreSQL, MLflow, a local JSON file, or Phoenix —
    through an adapter. The orchestrator and batch use case never know.
    """

    async def save_result(self, result: EvalResult) -> None: ...

    async def load_result(self, eval_result_id: str) -> EvalResult | None: ...

    async def list_results_for_trace(self, trace_id: str) -> list[EvalResult]: ...

    async def save_job(self, job: BatchEvalJob) -> None: ...

    async def load_job(self, job_id: str) -> BatchEvalJob | None: ...


@runtime_checkable
class DatasetStorePort(Protocol):
    """
    Loads and saves versioned eval datasets.

    Datasets can be stored as JSON files, in a database, or in a registry
    like MLflow. This port abstracts that choice.
    """

    async def load(self, dataset_id: str) -> EvalDataset | None: ...

    async def save(self, dataset: EvalDataset) -> None: ...

    async def list_datasets(self) -> list[dict]: ...  # metadata only
