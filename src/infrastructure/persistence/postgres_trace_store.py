"""
Postgres TraceStorePort adapter.

Stores the full GeneratedAnswer payload as JSONB plus queryable columns for
common operational filters. This keeps the port stable while allowing the
schema to grow incrementally.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from domain.entities import (
    GeneratedAnswer,
    HumanFeedback,
    Query,
    RetrievedChunk,
    RetrievedContext,
)
from domain.exceptions import TraceNotFoundError
from domain.value_objects import ChunkPosition, ModelIdentifier, RelevanceScore, TokenCount


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS rag_traces (
    trace_id TEXT PRIMARY KEY,
    session_id TEXT NULL,
    model_identifier TEXT NOT NULL,
    answer_json JSONB NOT NULL,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rag_traces_created_at
    ON rag_traces (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_rag_traces_session_id
    ON rag_traces (session_id);

CREATE TABLE IF NOT EXISTS rag_feedback (
    id BIGSERIAL PRIMARY KEY,
    trace_id TEXT NOT NULL,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT NULL,
    reviewer_id TEXT NULL,
    submitted_at TIMESTAMPTZ NOT NULL,
    FOREIGN KEY (trace_id) REFERENCES rag_traces(trace_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_rag_feedback_trace_id
    ON rag_feedback (trace_id);
"""


class PostgresTraceStore:
    def __init__(
        self,
        dsn: str,
        pool: Any | None = None,
        auto_create_schema: bool = True,
    ) -> None:
        self._dsn = dsn
        self._pool = pool
        self._auto_create_schema = auto_create_schema
        self._initialized = False

    async def _get_pool(self):
        if self._pool is None:
            try:
                import asyncpg
            except ImportError as exc:  # pragma: no cover - dependency guard
                raise RuntimeError("asyncpg package required for PostgresTraceStore") from exc
            self._pool = await asyncpg.create_pool(dsn=self._dsn)
        if self._auto_create_schema and not self._initialized:
            await self.init_schema()
        return self._pool

    async def init_schema(self) -> None:
        pool = self._pool
        if pool is None:
            try:
                import asyncpg
            except ImportError as exc:  # pragma: no cover - dependency guard
                raise RuntimeError("asyncpg package required for PostgresTraceStore") from exc
            pool = self._pool = await asyncpg.create_pool(dsn=self._dsn)
        async with pool.acquire() as conn:
            await conn.execute(SCHEMA_SQL)
        self._initialized = True

    async def ping(self) -> None:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            await conn.fetchval("SELECT 1")

    async def save(self, answer: GeneratedAnswer) -> None:
        pool = await self._get_pool()
        payload = _answer_to_payload(answer)
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO rag_traces (
                    trace_id, session_id, model_identifier, answer_json, metadata, created_at
                )
                VALUES ($1, $2, $3, $4::jsonb, $5::jsonb, $6)
                ON CONFLICT (trace_id) DO UPDATE SET
                    session_id = EXCLUDED.session_id,
                    model_identifier = EXCLUDED.model_identifier,
                    answer_json = EXCLUDED.answer_json,
                    metadata = EXCLUDED.metadata,
                    created_at = EXCLUDED.created_at
                """,
                answer.trace_id,
                answer.query.session_id,
                str(answer.model),
                json.dumps(payload),
                json.dumps(answer.metadata),
                answer.created_at,
            )

    async def load(self, trace_id: str) -> GeneratedAnswer:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT answer_json FROM rag_traces WHERE trace_id = $1",
                trace_id,
            )
        if row is None:
            raise TraceNotFoundError(trace_id)
        return _payload_to_answer(_coerce_json(row["answer_json"]))

    async def save_feedback(self, feedback: HumanFeedback) -> None:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO rag_feedback (
                    trace_id, rating, comment, reviewer_id, submitted_at
                )
                VALUES ($1, $2, $3, $4, $5)
                """,
                feedback.trace_id,
                feedback.rating,
                feedback.comment,
                feedback.reviewer_id,
                feedback.submitted_at,
            )

    async def list_traces(
        self,
        limit: int = 50,
        offset: int = 0,
        session_id: str | None = None,
    ) -> list[GeneratedAnswer]:
        pool = await self._get_pool()
        async with pool.acquire() as conn:
            if session_id is None:
                rows = await conn.fetch(
                    """
                    SELECT answer_json FROM rag_traces
                    ORDER BY created_at DESC
                    LIMIT $1 OFFSET $2
                    """,
                    limit,
                    offset,
                )
            else:
                rows = await conn.fetch(
                    """
                    SELECT answer_json FROM rag_traces
                    WHERE session_id = $1
                    ORDER BY created_at DESC
                    LIMIT $2 OFFSET $3
                    """,
                    session_id,
                    limit,
                    offset,
                )
        return [_payload_to_answer(_coerce_json(row["answer_json"])) for row in rows]


def _coerce_json(value: Any) -> dict:
    if isinstance(value, str):
        return json.loads(value)
    return dict(value)


def _dt(value: datetime) -> str:
    return value.isoformat()


def _answer_to_payload(answer: GeneratedAnswer) -> dict[str, Any]:
    return {
        "text": answer.text,
        "trace_id": answer.trace_id,
        "model": {
            "provider": answer.model.provider,
            "name": answer.model.name,
        },
        "query": {
            "text": answer.query.text,
            "id": answer.query.id,
            "session_id": answer.query.session_id,
            "created_at": _dt(answer.query.created_at),
        },
        "context": {
            "retrieved_at": _dt(answer.context.retrieved_at),
            "chunks": [
                {
                    "content": chunk.content,
                    "source_id": chunk.source_id,
                    "relevance_score": float(chunk.relevance_score),
                    "metadata": chunk.metadata,
                    "position": (
                        None
                        if chunk.position is None
                        else {
                            "document_id": chunk.position.document_id,
                            "chunk_index": chunk.position.chunk_index,
                            "start_char": chunk.position.start_char,
                            "end_char": chunk.position.end_char,
                        }
                    ),
                }
                for chunk in answer.context.chunks
            ],
        },
        "prompt_tokens": answer.prompt_tokens.value if answer.prompt_tokens else None,
        "completion_tokens": (
            answer.completion_tokens.value if answer.completion_tokens else None
        ),
        "metadata": answer.metadata,
        "created_at": _dt(answer.created_at),
    }


def _payload_to_answer(payload: dict[str, Any]) -> GeneratedAnswer:
    query_data = payload["query"]
    query = Query(
        text=query_data["text"],
        id=query_data["id"],
        session_id=query_data.get("session_id"),
        created_at=datetime.fromisoformat(query_data["created_at"]),
    )

    chunks = []
    for item in payload["context"]["chunks"]:
        position_data = item.get("position")
        chunks.append(
            RetrievedChunk(
                content=item["content"],
                source_id=item["source_id"],
                relevance_score=RelevanceScore(float(item["relevance_score"])),
                metadata=item.get("metadata") or {},
                position=(
                    None
                    if position_data is None
                    else ChunkPosition(
                        document_id=position_data["document_id"],
                        chunk_index=position_data["chunk_index"],
                        start_char=position_data["start_char"],
                        end_char=position_data["end_char"],
                    )
                ),
            )
        )

    context = RetrievedContext(
        query=query,
        chunks=chunks,
        retrieved_at=datetime.fromisoformat(payload["context"]["retrieved_at"]),
    )
    model = ModelIdentifier(
        provider=payload["model"]["provider"],
        name=payload["model"]["name"],
    )
    prompt_tokens = payload.get("prompt_tokens")
    completion_tokens = payload.get("completion_tokens")

    return GeneratedAnswer(
        text=payload["text"],
        query=query,
        context=context,
        model=model,
        trace_id=payload["trace_id"],
        prompt_tokens=TokenCount(prompt_tokens) if prompt_tokens is not None else None,
        completion_tokens=(
            TokenCount(completion_tokens) if completion_tokens is not None else None
        ),
        metadata=payload.get("metadata") or {},
        created_at=datetime.fromisoformat(payload["created_at"]),
    )
