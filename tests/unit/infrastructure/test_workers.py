from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from domain.exceptions import DocumentAlreadyExistsError
from workers.batch_eval_worker import WorkerSettings as BatchWorkerSettings
from workers.batch_eval_worker import get_worker_settings as get_batch_worker_settings
from workers.batch_eval_worker import run_batch_evaluation
from workers.ingestion_worker import WorkerSettings as IngestionWorkerSettings
from workers.ingestion_worker import get_worker_settings as get_ingestion_worker_settings
from workers.ingestion_worker import ingest_document_job


class TestBatchEvalWorker:
    @pytest.mark.asyncio
    async def test_run_batch_evaluation_returns_serializable_summary(self):
        result = SimpleNamespace(
            job_id="job-1",
            dataset_name="Golden",
            total_cases=5,
            completed=4,
            failed=1,
            average_scores={"faithfulness": 0.82},
            passed_quality_gate=False,
        )
        use_case = MagicMock()
        use_case.execute = AsyncMock(return_value=result)
        container = SimpleNamespace(batch_eval_use_case=use_case)

        summary = await run_batch_evaluation(
            {"container": container},
            dataset_id="golden-v1",
            sample_size=3,
            max_concurrency=8,
        )

        assert summary == {
            "job_id": "job-1",
            "dataset_name": "Golden",
            "total_cases": 5,
            "completed": 4,
            "failed": 1,
            "average_scores": {"faithfulness": 0.82},
            "passed_quality_gate": False,
        }
        request = use_case.execute.await_args.args[0]
        assert request.dataset_id == "golden-v1"
        assert request.sample_size == 3
        assert request.max_concurrency == 8

    @pytest.mark.asyncio
    async def test_on_startup_initializes_container_in_context(self):
        ctx: dict[str, object] = {}
        settings = SimpleNamespace(app_env="test", redis_url="redis://cache:6379")
        container = object()

        with patch("config.settings.Settings", return_value=settings), \
             patch("config.container.init_container", return_value=container):
            await BatchWorkerSettings.on_startup(ctx)

        assert ctx["container"] is container

    def test_get_worker_settings_uses_settings_redis_url(self):
        settings = SimpleNamespace(redis_url="redis://queue:6379")
        redis_settings = object()

        with patch("config.settings.Settings", return_value=settings), \
             patch("arq.connections.RedisSettings.from_dsn", return_value=redis_settings) as from_dsn:
            worker_settings = get_batch_worker_settings()

        assert worker_settings is BatchWorkerSettings
        assert BatchWorkerSettings.redis_settings is redis_settings
        from_dsn.assert_called_once_with("redis://queue:6379")


class TestIngestionWorker:
    @pytest.mark.asyncio
    async def test_ingest_document_job_returns_summary(self):
        result = SimpleNamespace(
            document_id="doc-1",
            source_uri="file://policy.md",
            chunk_count=6,
        )
        use_case = MagicMock()
        use_case.execute = AsyncMock(return_value=result)
        container = SimpleNamespace(ingest_use_case=use_case)

        summary = await ingest_document_job(
            {"container": container},
            content="policy content",
            source_uri="file://policy.md",
            metadata={"category": "returns"},
        )

        assert summary == {
            "document_id": "doc-1",
            "source_uri": "file://policy.md",
            "chunk_count": 6,
        }
        request = use_case.execute.await_args.args[0]
        assert request.content == "policy content"
        assert request.source_uri == "file://policy.md"
        assert request.metadata == {"category": "returns"}

    @pytest.mark.asyncio
    async def test_ingest_document_job_returns_skipped_on_duplicate(self):
        use_case = MagicMock()
        use_case.execute = AsyncMock(side_effect=DocumentAlreadyExistsError("exists"))
        container = SimpleNamespace(ingest_use_case=use_case)

        summary = await ingest_document_job(
            {"container": container},
            content="policy content",
            source_uri="file://policy.md",
        )

        assert summary == {
            "skipped": True,
            "source_uri": "file://policy.md",
            "reason": "already_exists",
        }

    @pytest.mark.asyncio
    async def test_on_startup_initializes_container_in_context(self):
        ctx: dict[str, object] = {}
        settings = SimpleNamespace(app_env="test", redis_url="redis://cache:6379")
        container = object()

        with patch("config.settings.Settings", return_value=settings), \
             patch("config.container.init_container", return_value=container):
            await IngestionWorkerSettings.on_startup(ctx)

        assert ctx["container"] is container

    def test_get_worker_settings_uses_settings_redis_url(self):
        settings = SimpleNamespace(redis_url="redis://queue:6379")
        redis_settings = object()

        with patch("config.settings.Settings", return_value=settings), \
             patch("arq.connections.RedisSettings.from_dsn", return_value=redis_settings) as from_dsn:
            worker_settings = get_ingestion_worker_settings()

        assert worker_settings is IngestionWorkerSettings
        assert IngestionWorkerSettings.redis_settings is redis_settings
        from_dsn.assert_called_once_with("redis://queue:6379")