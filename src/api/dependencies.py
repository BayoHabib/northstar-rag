"""
FastAPI dependency providers.

These functions are injected via Depends() in routers.
They retrieve pre-built use cases from the container.

Why not build use cases directly in Depends()?
- Use cases are stateless and expensive to reconstruct per-request.
- The container ensures a single instance with properly wired adapters.
- Tests can override these with TestClient's dependency_overrides.
"""

from __future__ import annotations

from fastapi import HTTPException, Request, status

from api.authorization import AuthContext
from application.answer_question import AnswerQuestionUseCase
from application.profiles import ProfileFeatureDisabledError
from application.ingest_document import IngestDocumentUseCase
from application.secondary_use_cases import (
    RetrieveChunksUseCase,
    StreamAnswerUseCase,
    SubmitFeedbackUseCase,
)
from evaluation.batch_eval import BatchEvaluationUseCase
from evaluation.ports.scorer import DatasetStorePort


def _container(request: Request):
    return request.app.state.container


def _feature_disabled() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="Feature not available for active assistant profile.",
    )


def _require_feature(request: Request, feature: str) -> None:
    try:
        _container(request).profile_policy.require_enabled(feature)
    except ProfileFeatureDisabledError as exc:
        raise _feature_disabled() from exc


def get_answer_use_case(request: Request) -> AnswerQuestionUseCase:
    return _container(request).answer_use_case


def get_stream_use_case(request: Request) -> StreamAnswerUseCase:
    return _container(request).stream_use_case


def get_ingest_use_case(request: Request) -> IngestDocumentUseCase:
    return _container(request).ingest_use_case


def get_retrieve_chunks_use_case(request: Request) -> RetrieveChunksUseCase:
    return _container(request).retrieve_chunks_use_case


def get_feedback_use_case(request: Request) -> SubmitFeedbackUseCase:
    return _container(request).feedback_use_case


def get_batch_eval_use_case(request: Request) -> BatchEvaluationUseCase:
    return _container(request).batch_eval_use_case


def get_dataset_store(request: Request) -> DatasetStorePort:
    return _container(request).dataset_store


def get_auth_context(request: Request) -> AuthContext:
    return AuthContext(
        scopes=set(getattr(request.state, "auth_scopes", set())),
        tenant_id=getattr(request.state, "tenant_id", None),
        role=getattr(request.state, "auth_role", None),
    )


def require_streaming_enabled(request: Request) -> None:
    _require_feature(request, "streaming")


def require_feedback_enabled(request: Request) -> None:
    _require_feature(request, "feedback")
