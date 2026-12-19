from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest

from domain.entities import GeneratedAnswer, HumanFeedback, Query, RetrievedChunk, RetrievedContext
from domain.exceptions import TraceNotFoundError
from domain.value_objects import ChunkPosition, ModelIdentifier, RelevanceScore, TokenCount
from infrastructure.persistence.postgres_trace_store import (
    SCHEMA_SQL,
    PostgresTraceStore,
    _answer_to_payload,
    _payload_to_answer,
)


class _FakeAcquire:
    def __init__(self, conn):
        self._conn = conn

    async def __aenter__(self):
        return self._conn

    async def __aexit__(self, exc_type, exc, tb):
        return None


class _FakePool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        return _FakeAcquire(self._conn)


class _FakeConnection:
    def __init__(self):
        self.executed = []
        self.trace_payloads = {}
        self.feedback = []

    async def execute(self, sql, *args):
        self.executed.append((sql, args))
        if "INSERT INTO rag_traces" in sql:
            self.trace_payloads[args[0]] = args[3]
        if "INSERT INTO rag_feedback" in sql:
            self.feedback.append(args)

    async def fetchrow(self, sql, trace_id):
        payload = self.trace_payloads.get(trace_id)
        if payload is None:
            return None
        return {"answer_json": payload}

    async def fetch(self, sql, *args):
        return [{"answer_json": payload} for payload in self.trace_payloads.values()]

    async def fetchval(self, sql):
        return 1


def _answer_with_position() -> GeneratedAnswer:
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    query = Query(
        text="How do I reset my password?",
        id="query-001",
        session_id="session-001",
        created_at=now,
    )
    chunk = RetrievedChunk(
        content="Use the password reset link from the account page.",
        source_id="kb-password",
        relevance_score=RelevanceScore(0.91),
        position=ChunkPosition(
            document_id="doc-password",
            chunk_index=2,
            start_char=120,
            end_char=240,
        ),
        metadata={"category": "account"},
    )
    context = RetrievedContext(
        query=query,
        chunks=[chunk],
        retrieved_at=now,
    )
    return GeneratedAnswer(
        text="Open the account page and use the password reset link.",
        query=query,
        context=context,
        model=ModelIdentifier(provider="openai", name="gpt-4o"),
        trace_id="trace-001",
        prompt_tokens=TokenCount(12),
        completion_tokens=TokenCount(18),
        metadata={"assistant_profile": "support_assistant"},
        created_at=now,
    )


def test_schema_defines_trace_and_feedback_tables():
    assert "CREATE TABLE IF NOT EXISTS rag_traces" in SCHEMA_SQL
    assert "CREATE TABLE IF NOT EXISTS rag_feedback" in SCHEMA_SQL
    assert "FOREIGN KEY (trace_id) REFERENCES rag_traces(trace_id)" in SCHEMA_SQL


def test_payload_round_trip_preserves_domain_fields():
    answer = _answer_with_position()

    restored = _payload_to_answer(_answer_to_payload(answer))

    assert restored.trace_id == answer.trace_id
    assert restored.text == answer.text
    assert restored.query.session_id == "session-001"
    assert restored.model == answer.model
    assert restored.prompt_tokens == TokenCount(12)
    assert restored.completion_tokens == TokenCount(18)
    assert restored.metadata["assistant_profile"] == "support_assistant"
    assert restored.context.chunks[0].position == answer.context.chunks[0].position
    assert restored.context.chunks[0].metadata["category"] == "account"


@pytest.mark.asyncio
async def test_postgres_store_save_load_list_and_feedback_use_pool():
    answer = _answer_with_position()
    conn = _FakeConnection()
    store = PostgresTraceStore(dsn="unused", pool=_FakePool(conn))

    await store.save(answer)
    loaded = await store.load(answer.trace_id)
    traces = await store.list_traces(limit=10)
    await store.save_feedback(
        HumanFeedback(
            trace_id=answer.trace_id,
            rating=5,
            comment="Helpful",
            reviewer_id="reviewer-1",
        )
    )
    await store.ping()

    assert loaded.trace_id == answer.trace_id
    assert traces[0].trace_id == answer.trace_id
    assert conn.feedback[0][0] == answer.trace_id
    assert conn.feedback[0][1] == 5
    assert any("CREATE TABLE IF NOT EXISTS rag_traces" in sql for sql, _ in conn.executed)
    saved_payload = json.loads(conn.trace_payloads[answer.trace_id])
    assert saved_payload["metadata"]["assistant_profile"] == "support_assistant"


@pytest.mark.asyncio
async def test_postgres_store_load_missing_trace_raises():
    conn = _FakeConnection()
    store = PostgresTraceStore(dsn="unused", pool=_FakePool(conn), auto_create_schema=False)

    with pytest.raises(TraceNotFoundError):
        await store.load("missing-trace")
