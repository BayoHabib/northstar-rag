"""
Batch Evaluation Worker

Background worker for long-running batch evaluations.
Uses ARQ (async Redis Queue) — a lightweight async task queue.

Why a separate worker for batch eval?
- Batch eval jobs can run for minutes on large datasets.
- They block async event loops if run synchronously in the API process.
- They can be GPU/LLM-call intensive — benefit from independent scaling.
- Worker failures don't affect API availability.

The worker imports from application/ and evaluation/ only.
It uses the same Container as the API — same ports, same adapters.
This is the key advantage of clean architecture: the deployment boundary
is orthogonal to the architectural boundary.

Deployment options (without changing this code):
- Same process (dev): run with `arq workers.batch_eval_worker.WorkerSettings`
- Separate container (prod): add a worker service to docker-compose
- Kubernetes job (scale): deploy as a separate Deployment
"""

from __future__ import annotations

import logging
import os
from typing import Any

from arq.connections import RedisSettings

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Task definition
# ---------------------------------------------------------------------------


async def run_batch_evaluation(
    ctx: dict[str, Any],
    dataset_id: str,
    sample_size: int | None = None,
    max_concurrency: int = 4,
) -> dict:
    """
    ARQ task: runs a full batch evaluation job.

    Args:
        ctx: ARQ context (contains the container, injected at startup).
        dataset_id: ID of the dataset in the DatasetStore.
        sample_size: If set, only evaluate this many randomly sampled cases.
        max_concurrency: How many cases to score in parallel.

    Returns:
        A dict summary of the job result (JSON-serializable).
    """
    container = ctx["container"]
    use_case = container.batch_eval_use_case

    from evaluation.batch_eval import BatchEvalRequest

    logger.info(
        "Worker: starting batch eval | dataset_id=%s sample=%s concurrency=%d",
        dataset_id, sample_size, max_concurrency,
    )

    result = await use_case.execute(
        BatchEvalRequest(
            dataset_id=dataset_id,
            max_concurrency=max_concurrency,
            sample_size=sample_size,
        )
    )

    summary = {
        "job_id": result.job_id,
        "dataset_name": result.dataset_name,
        "total_cases": result.total_cases,
        "completed": result.completed,
        "failed": result.failed,
        "average_scores": result.average_scores,
        "passed_quality_gate": result.passed_quality_gate,
    }

    logger.info(
        "Worker: batch eval complete | job_id=%s passed=%s scores=%s",
        result.job_id, result.passed_quality_gate, result.average_scores,
    )

    return summary


# ---------------------------------------------------------------------------
# ARQ worker settings
# ---------------------------------------------------------------------------


class WorkerSettings:
    """
    ARQ worker configuration.

    ARQ reads this class to configure the worker process.
    Functions listed in `functions` become available task types.
    """

    functions = [run_batch_evaluation]
    redis_settings = RedisSettings.from_dsn(
        os.getenv("REDIS_URL", "redis://localhost:6379")
    )

    @staticmethod
    async def on_startup(ctx: dict[str, Any]) -> None:
        """
        Called once when the worker process starts.
        Initializes the DI container and stores it in the ARQ context
        so all tasks can access use cases through it.
        """
        from config.container import init_container
        from config.settings import Settings

        settings = Settings()
        container = init_container(settings)
        ctx["container"] = container

        logger.info(
            "Batch eval worker started | env=%s", settings.app_env
        )

    @staticmethod
    async def on_shutdown(ctx: dict[str, Any]) -> None:
        logger.info("Batch eval worker shutting down.")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def get_worker_settings() -> type[WorkerSettings]:
    """
    Returns the WorkerSettings class with Redis URL injected from config.
    Called by ARQ's CLI: `arq workers.batch_eval_worker.get_worker_settings`
    """
    from config.settings import Settings
    from arq.connections import RedisSettings

    settings = Settings()
    WorkerSettings.redis_settings = RedisSettings.from_dsn(settings.redis_url)
    return WorkerSettings
