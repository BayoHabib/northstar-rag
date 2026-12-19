"""
Q&A Router — FastAPI routing for answer and streaming endpoints.

Responsibilities of this module:
- HTTP routing and method binding.
- Pydantic schema → Application DTO mapping.
- Application DTO → Pydantic schema mapping.
- Domain exception → HTTP status code mapping.
- SSE streaming response setup.

What this module does NOT do:
- Does not contain business logic.
- Does not know about Haystack, OpenAI, or any infrastructure.
- Does not validate domain rules (that's the use case's job).
"""

from __future__ import annotations

import logging
import time

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from api.dependencies import (
    get_answer_use_case,
    get_feedback_use_case,
    get_stream_use_case,
    require_feedback_enabled,
    require_streaming_enabled,
)
from api.schemas.qa import (
    AnswerQuestionRequestSchema,
    AnswerQuestionResponseSchema,
    FeedbackRequestSchema,
    FeedbackResponseSchema,
    SourceReferenceSchema,
    StreamAnswerRequestSchema,
)
from application.answer_question import AnswerQuestionUseCase
from application.costs import estimate_llm_cost_usd
from application.dtos import (
    AnswerQuestionRequest,
    StreamAnswerRequest,
    SubmitFeedbackRequest,
)
from application.secondary_use_cases import StreamAnswerUseCase, SubmitFeedbackUseCase
from domain.exceptions import (
    DomainError,
    GenerationError,
    InsufficientContextError,
    QueryValidationError,
    RetrievalError,
)

from api.prometheus_metrics import RAG_ANSWERS_TOTAL, RAG_ANSWER_DURATION, RAG_COST_USD_TOTAL

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/qa", tags=["Q&A"])


# ---------------------------------------------------------------------------
# Exception → HTTP mapping
# This lives in the router, not in the use case or domain.
# ---------------------------------------------------------------------------

_DOMAIN_ERROR_MAP: dict[type[DomainError], int] = {
    InsufficientContextError: status.HTTP_422_UNPROCESSABLE_CONTENT,
    QueryValidationError: status.HTTP_400_BAD_REQUEST,
    RetrievalError: status.HTTP_503_SERVICE_UNAVAILABLE,
    GenerationError: status.HTTP_503_SERVICE_UNAVAILABLE,
}


def _to_http(exc: DomainError) -> HTTPException:
    status_code = _DOMAIN_ERROR_MAP.get(type(exc), status.HTTP_500_INTERNAL_SERVER_ERROR)
    return HTTPException(status_code=status_code, detail=str(exc))


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/answer",
    response_model=AnswerQuestionResponseSchema,
    status_code=status.HTTP_200_OK,
    summary="Answer a question using RAG",
    description=(
        "Retrieves relevant context from the knowledge base and generates "
        "a grounded answer. Returns source references and a trace_id for "
        "feedback and evaluation."
    ),
)
async def answer_question(
    request: Request,
    body: AnswerQuestionRequestSchema,
    use_case: AnswerQuestionUseCase = Depends(get_answer_use_case),
) -> AnswerQuestionResponseSchema:
    _start = time.perf_counter()
    _profile = getattr(getattr(request.app.state, "container", None), "profile", None)
    _profile_name = _profile.name if _profile is not None else "unknown"
    _tenant = (getattr(request.state, "tenant_id", None) or "none").strip() or "none"
    try:
        result = await use_case.execute(
            AnswerQuestionRequest(
                question=body.question,
                session_id=body.session_id,
                top_k=body.top_k,
            )
        )
    except DomainError as exc:
        logger.info("Domain error in answer_question: %s", exc)
        _provider = "unknown"
        RAG_ANSWERS_TOTAL.labels(provider=_provider, profile=_profile_name, status="error", tenant=_tenant).inc()
        RAG_ANSWER_DURATION.observe(time.perf_counter() - _start)
        raise _to_http(exc)
    except Exception as exc:
        logger.exception("Unexpected error in answer_question")
        RAG_ANSWERS_TOTAL.labels(provider="unknown", profile=_profile_name, status="error", tenant=_tenant).inc()
        RAG_ANSWER_DURATION.observe(time.perf_counter() - _start)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="An unexpected error occurred.",
        ) from exc

    _duration = time.perf_counter() - _start
    _provider = result.model_identifier.split("/")[0] if "/" in result.model_identifier else result.model_identifier
    RAG_ANSWERS_TOTAL.labels(provider=_provider, profile=_profile_name, status="success", tenant=_tenant).inc()
    RAG_ANSWER_DURATION.observe(_duration)

    if result.prompt_tokens is not None and result.completion_tokens is not None:
        _container = getattr(request.app.state, "container", None)
        _settings = getattr(_container, "settings", None)
        _prompt_rate = getattr(_settings, "llm_prompt_token_cost_per_1k", 0.0) or 0.0
        _completion_rate = getattr(_settings, "llm_completion_token_cost_per_1k", 0.0) or 0.0
        _cost = estimate_llm_cost_usd(
            result.prompt_tokens,
            result.completion_tokens,
            _prompt_rate,
            _completion_rate,
        )
        if _cost > 0:
            RAG_COST_USD_TOTAL.inc(_cost)

    return AnswerQuestionResponseSchema(
        answer_text=result.answer_text,
        trace_id=result.trace_id,
        model_identifier=result.model_identifier,
        sources=[
            SourceReferenceSchema(
                source_id=s.source_id,
                relevance_score=s.relevance_score,
                excerpt=s.excerpt,
            )
            for s in result.sources
        ],
    )


@router.post(
    "/stream",
    summary="Stream an answer using RAG (SSE)",
    description=(
        "Streaming variant of /answer. Returns Server-Sent Events. "
        "Each event is a text chunk. The stream ends with a final "
        "'[DONE]' event."
    ),
)
async def stream_answer(
    body: StreamAnswerRequestSchema,
    _feature_enabled: None = Depends(require_streaming_enabled),
    use_case: StreamAnswerUseCase = Depends(get_stream_use_case),
) -> StreamingResponse:
    try:
        token_stream = await use_case.execute(
            StreamAnswerRequest(
                question=body.question,
                session_id=body.session_id,
                top_k=body.top_k,
            )
        )
    except DomainError as exc:
        raise _to_http(exc)

    async def sse_generator():
        try:
            async for chunk in token_stream:
                yield f"data: {chunk}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as exc:
            logger.error("Stream interrupted: %s", exc)
            yield "data: [ERROR]\n\n"

    return StreamingResponse(
        sse_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/feedback",
    response_model=FeedbackResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Submit human feedback on an answer",
)
async def submit_feedback(
    body: FeedbackRequestSchema,
    _feature_enabled: None = Depends(require_feedback_enabled),
    use_case: SubmitFeedbackUseCase = Depends(get_feedback_use_case),
) -> FeedbackResponseSchema:
    try:
        result = await use_case.execute(
            SubmitFeedbackRequest(
                trace_id=body.trace_id,
                rating=body.rating,
                comment=body.comment,
                reviewer_id=body.reviewer_id,
            )
        )
    except DomainError as exc:
        raise _to_http(exc)

    return FeedbackResponseSchema(trace_id=result.trace_id, accepted=result.accepted)
