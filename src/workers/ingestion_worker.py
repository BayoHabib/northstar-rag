"""
Ingestion Worker

Background worker for document ingestion.
Decouples the HTTP ingest endpoint from the actual chunking + embedding work,
which can be slow for large documents.

The HTTP endpoint accepts the document and enqueues a job immediately (fast).
This worker picks it up and runs IngestDocumentUseCase asynchronously.

Same Container pattern as batch_eval_worker — same ports, same adapters,
different deployment boundary.
"""

from __future__ import annotations

import logging
import os
from typing import Any

from arq.connections import RedisSettings

logger = logging.getLogger(__name__)


async def ingest_document_job(
    ctx: dict[str, Any],
    content: str,
    source_uri: str,
    metadata: dict | None = None,
) -> dict:
    """
    ARQ task: ingests a single document asynchronously.

    Args:
        ctx: ARQ context with initialized container.
        content: Full document text.
        source_uri: Unique document URI.
        metadata: Optional metadata dict.

    Returns:
        Summary dict with document_id and chunk_count.
    """
    container = ctx["container"]
    use_case = container.ingest_use_case

    from application.dtos import IngestDocumentRequest
    from domain.exceptions import DocumentAlreadyExistsError

    logger.info("Worker: ingesting document | uri=%s", source_uri)

    try:
        result = await use_case.execute(
            IngestDocumentRequest(
                content=content,
                source_uri=source_uri,
                metadata=metadata or {},
            )
        )
    except DocumentAlreadyExistsError:
        logger.warning("Worker: document already exists, skipping | uri=%s", source_uri)
        return {"skipped": True, "source_uri": source_uri, "reason": "already_exists"}

    logger.info(
        "Worker: ingestion complete | document_id=%s chunks=%d",
        result.document_id, result.chunk_count,
    )

    return {
        "document_id": result.document_id,
        "source_uri": result.source_uri,
        "chunk_count": result.chunk_count,
    }


class WorkerSettings:
    functions = [ingest_document_job]
    redis_settings = RedisSettings.from_dsn(
        os.getenv("REDIS_URL", "redis://localhost:6379")
    )

    @staticmethod
    async def on_startup(ctx: dict[str, Any]) -> None:
        from config.container import init_container
        from config.settings import Settings

        settings = Settings()
        container = init_container(settings)
        ctx["container"] = container
        logger.info("Ingestion worker started | env=%s", settings.app_env)

    @staticmethod
    async def on_shutdown(ctx: dict[str, Any]) -> None:
        logger.info("Ingestion worker shutting down.")


def get_worker_settings() -> type[WorkerSettings]:
    from config.settings import Settings
    from arq.connections import RedisSettings

    settings = Settings()
    WorkerSettings.redis_settings = RedisSettings.from_dsn(settings.redis_url)
    return WorkerSettings
