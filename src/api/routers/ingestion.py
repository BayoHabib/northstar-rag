"""
Ingestion Router
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status

from api.authorization import AuthContext, enforce_ingestion_project_access
from api.dependencies import get_auth_context, get_ingest_use_case, get_retrieve_chunks_use_case
from api.schemas.evaluation import (
    RetrieveChunksRequestSchema,
    RetrieveChunksResponseSchema,
    RetrievedChunkSchema,
)
from api.schemas.evaluation import IngestDocumentRequestSchema, IngestDocumentResponseSchema
from application.dtos import IngestDocumentRequest, RetrieveChunksRequest
from application.ingest_document import IngestDocumentUseCase
from application.secondary_use_cases import RetrieveChunksUseCase
from domain.exceptions import DocumentAlreadyExistsError, DomainError, IngestionError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/ingestion", tags=["Ingestion"])


@router.post(
    "/documents",
    response_model=IngestDocumentResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a document into the knowledge base",
)
async def ingest_document(
    request: Request,
    body: IngestDocumentRequestSchema,
    auth: AuthContext = Depends(get_auth_context),
    use_case: IngestDocumentUseCase = Depends(get_ingest_use_case),
) -> IngestDocumentResponseSchema:
    metadata, project_id = enforce_ingestion_project_access(request, body.metadata)
    metadata.setdefault("auth_scopes", sorted(auth.scopes))
    if auth.tenant_id:
        metadata.setdefault("tenant_id", auth.tenant_id)
    if auth.role:
        metadata.setdefault("auth_role", auth.role)
    if project_id:
        metadata.setdefault("project_id", project_id)

    try:
        result = await use_case.execute(
            IngestDocumentRequest(
                content=body.content,
                source_uri=body.source_uri,
                metadata=metadata,
            )
        )
    except DocumentAlreadyExistsError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except IngestionError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    except DomainError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    return IngestDocumentResponseSchema(
        document_id=result.document_id,
        source_uri=result.source_uri,
        chunk_count=result.chunk_count,
    )


@router.post(
    "/retrieve-debug",
    response_model=RetrieveChunksResponseSchema,
    summary="Debug: retrieve chunks without generating an answer",
    description=(
        "Exposes raw retrieval results. Useful for debugging retrieval quality "
        "and as the retrieval-only endpoint for evaluation pipelines."
    ),
)
async def retrieve_chunks(
    body: RetrieveChunksRequestSchema,
    use_case: RetrieveChunksUseCase = Depends(get_retrieve_chunks_use_case),
) -> RetrieveChunksResponseSchema:
    try:
        result = await use_case.execute(
            RetrieveChunksRequest(
                query_text=body.query_text,
                top_k=body.top_k,
            )
        )
    except DomainError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))

    return RetrieveChunksResponseSchema(
        query_id=result.query_id,
        is_sufficient=result.is_sufficient,
        chunks=[
            RetrievedChunkSchema(
                content=chunk.content,
                source_id=chunk.source_id,
                relevance_score=chunk.relevance_score,
                is_relevant=chunk.is_relevant,
            )
            for chunk in result.chunks
        ],
    )
