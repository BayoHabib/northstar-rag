"""
Shared pytest fixtures.

Finishing sprint alignment:
- QuestionAnswered constructed with two-field contract (trace_id + query_text only).
- session_id removed from all event constructions.
- stream_use_case fixture added.
- All use case fixtures inject ContextSufficiencyEvaluator.
"""

from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "integration: marks tests requiring external services"
    )
    config.addinivalue_line(
        "markers", "slow: marks tests that take more than a few seconds"
    )


# ---------------------------------------------------------------------------
# Domain fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_query():
    from domain.entities import Query
    return Query(text="What is retrieval-augmented generation?", session_id="session-test")


@pytest.fixture
def relevant_chunk():
    from domain.entities import RetrievedChunk
    from domain.value_objects import RelevanceScore
    return RetrievedChunk(
        content="RAG combines retrieval with generation to ground LLM responses in facts.",
        source_id="doc-rag-001",
        relevance_score=RelevanceScore(0.91),
    )


@pytest.fixture
def irrelevant_chunk():
    from domain.entities import RetrievedChunk
    from domain.value_objects import RelevanceScore
    return RetrievedChunk(
        content="Some tangentially related text that scores poorly.",
        source_id="doc-weak-001",
        relevance_score=RelevanceScore(0.15),
    )


@pytest.fixture
def sufficient_context(sample_query, relevant_chunk):
    from domain.entities import RetrievedContext
    return RetrievedContext(query=sample_query, chunks=[relevant_chunk])


@pytest.fixture
def insufficient_context(sample_query, irrelevant_chunk):
    from domain.entities import RetrievedContext
    return RetrievedContext(query=sample_query, chunks=[irrelevant_chunk])


@pytest.fixture
def sample_answer(sample_query, sufficient_context):
    from domain.entities import GeneratedAnswer
    from domain.value_objects import ModelIdentifier, TokenCount
    return GeneratedAnswer(
        text="RAG stands for Retrieval-Augmented Generation. It combines...",
        query=sample_query,
        context=sufficient_context,
        model=ModelIdentifier(provider="openai", name="gpt-4o"),
        trace_id="test-trace-fixture",
        prompt_tokens=TokenCount(200),
        completion_tokens=TokenCount(80),
    )


@pytest.fixture
def sample_document():
    from domain.entities import Document
    return Document(
        content="This document explains the principles of RAG systems in detail.",
        source_uri="file://test-document.txt",
        metadata={"author": "test", "category": "ml"},
    )


# ---------------------------------------------------------------------------
# Policy fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def default_evaluator():
    from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
    return ContextSufficiencyEvaluator(RetrievalPolicy())


@pytest.fixture
def strict_evaluator():
    from application.policies import ContextSufficiencyEvaluator, RetrievalPolicy
    return ContextSufficiencyEvaluator(
        RetrievalPolicy(min_relevance_score=0.80, min_sufficient_chunks=2)
    )


# ---------------------------------------------------------------------------
# Infrastructure fixtures (in-memory)
# ---------------------------------------------------------------------------

@pytest.fixture
def in_memory_trace_store():
    from infrastructure.persistence.in_memory_trace_store import InMemoryTraceStore
    return InMemoryTraceStore()


@pytest.fixture
def in_memory_event_bus():
    from infrastructure.persistence.in_memory_event_bus import InMemoryEventBus
    return InMemoryEventBus(fire_and_forget=False)


@pytest.fixture
def in_memory_document_store():
    from infrastructure.persistence.in_memory_document_store import InMemoryDocumentStore
    return InMemoryDocumentStore()


@pytest.fixture
def in_memory_eval_store():
    from infrastructure.evaluation.in_memory_eval_store import InMemoryEvalStore
    return InMemoryEvalStore()


# ---------------------------------------------------------------------------
# Mock port fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_retriever(sufficient_context):
    r = AsyncMock()
    r.retrieve = AsyncMock(return_value=sufficient_context)
    return r


@pytest.fixture
def mock_llm(sample_answer):
    llm = MagicMock()
    llm.generate = AsyncMock(return_value=sample_answer)
    llm.model_identifier = sample_answer.model
    return llm


@pytest.fixture
def mock_event_bus():
    return AsyncMock()


@pytest.fixture
def mock_trace_store():
    return AsyncMock()


# ---------------------------------------------------------------------------
# Use case fixtures — all with evaluator injection
# ---------------------------------------------------------------------------

@pytest.fixture
def answer_use_case(mock_retriever, mock_llm, mock_trace_store,
                    mock_event_bus, default_evaluator):
    from application.answer_question import AnswerQuestionUseCase
    return AnswerQuestionUseCase(
        retriever=mock_retriever,
        llm=mock_llm,
        trace_store=mock_trace_store,
        event_bus=mock_event_bus,
        sufficiency_evaluator=default_evaluator,
    )


@pytest.fixture
def retrieve_chunks_use_case(mock_retriever, default_evaluator):
    from application.secondary_use_cases import RetrieveChunksUseCase
    return RetrieveChunksUseCase(
        retriever=mock_retriever,
        sufficiency_evaluator=default_evaluator,
    )


@pytest.fixture
def stream_use_case(mock_retriever, mock_llm, mock_trace_store,
                    mock_event_bus, default_evaluator):
    from application.secondary_use_cases import StreamAnswerUseCase
    return StreamAnswerUseCase(
        retriever=mock_retriever,
        llm=mock_llm,
        trace_store=mock_trace_store,
        event_bus=mock_event_bus,
        sufficiency_evaluator=default_evaluator,
    )


# ---------------------------------------------------------------------------
# Eval fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def sample_eval_case():
    from evaluation.domain.eval_case import EvalCase
    return EvalCase(
        trace_id="eval-fixture-001",
        question="What is RAG?",
        generated_answer="RAG stands for Retrieval-Augmented Generation.",
        retrieved_context="RAG combines retrieval with language model generation.",
        reference_answer="RAG is a technique that grounds LLM outputs in retrieved documents.",
        source_ids=["doc-rag-001"],
    )


@pytest.fixture
def stub_scorer():
    def _make(metric: str, value: float = 1.0):
        from evaluation.domain.eval_case import EvalScore
        scorer = MagicMock()
        scorer.metric_name = metric
        scorer.score = AsyncMock(
            return_value=EvalScore(metric_name=metric, value=value, scorer_id="stub")
        )
        return scorer
    return _make


@pytest.fixture
def eval_orchestrator(in_memory_eval_store, stub_scorer):
    from evaluation.orchestrator import EvalOrchestrator
    return EvalOrchestrator(
        scorers=[
            stub_scorer("faithfulness", 0.90),
            stub_scorer("answer_relevance", 0.85),
        ],
        eval_store=in_memory_eval_store,
        quality_thresholds={"faithfulness": 0.70, "answer_relevance": 0.65},
    )


# ---------------------------------------------------------------------------
# FastAPI test app
# ---------------------------------------------------------------------------

@pytest.fixture
def test_app():
    import os
    os.environ.setdefault("OPENAI_API_KEY", "sk-test-not-real")

    from config.settings import Settings
    settings = Settings(
        _env_file=None,
        app_env="development",
        llm_provider="openai",
        openai_api_key="sk-test-not-real",
        anthropic_api_key=None,
        gemini_api_key=None,
        api_key_auth_enabled=False,
        api_key=None,
        postgres_dsn=None,
        qdrant_api_key=None,
        retrieval_backend="memory",
        otel_console_exporter=False,
        otlp_endpoint=None,
    )

    from api.main import create_app
    return create_app(settings=settings)


@pytest.fixture
def test_client(test_app):
    from fastapi.testclient import TestClient
    with TestClient(test_app, raise_server_exceptions=False) as client:
        yield client
