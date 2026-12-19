"""
Evaluation Router — HTTP endpoints for triggering and querying evaluations.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.authorization import enforce_evaluation_dataset_access
from api.dependencies import get_batch_eval_use_case, get_dataset_store
from api.schemas.evaluation import (
    BatchEvalRequestSchema,
    BatchEvalResponseSchema,
    DatasetSummarySchema,
)
from evaluation.batch_eval import BatchEvalRequest, BatchEvaluationUseCase
from evaluation.ports.scorer import DatasetStorePort

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/evaluation", tags=["Evaluation"])


@router.post(
    "/batch",
    response_model=BatchEvalResponseSchema,
    status_code=status.HTTP_200_OK,
    summary="Run batch evaluation against a dataset",
    description=(
        "Triggers a synchronous batch evaluation run. "
        "For large datasets, use the async worker endpoint instead."
    ),
)
async def run_batch_eval(
    request: Request,
    body: BatchEvalRequestSchema,
    use_case: BatchEvaluationUseCase = Depends(get_batch_eval_use_case),
) -> BatchEvalResponseSchema:
    enforce_evaluation_dataset_access(request, body.dataset_id)

    try:
        result = await use_case.execute(
            BatchEvalRequest(
                dataset_id=body.dataset_id,
                max_concurrency=body.max_concurrency,
                sample_size=body.sample_size,
            )
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except Exception as exc:
        logger.exception("Batch eval failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch evaluation failed: {exc}",
        )

    return BatchEvalResponseSchema(
        job_id=result.job_id,
        dataset_name=result.dataset_name,
        total_cases=result.total_cases,
        completed=result.completed,
        failed=result.failed,
        average_scores=result.average_scores,
        passed_quality_gate=result.passed_quality_gate,
    )


@router.get(
    "/datasets",
    response_model=list[DatasetSummarySchema],
    summary="List available evaluation datasets",
)
async def list_datasets(
    dataset_store: DatasetStorePort = Depends(get_dataset_store),
) -> list[DatasetSummarySchema]:
    summaries = await dataset_store.list_datasets()
    return [DatasetSummarySchema(**s) for s in summaries]
