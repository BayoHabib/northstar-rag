from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from fastapi.responses import Response

from api.middleware.kpi_tracker import KpiTracker, build_kpi_middleware


@pytest.mark.asyncio
async def test_snapshot_empty_defaults_to_zeroes() -> None:
    tracker = KpiTracker(max_entries=50)

    snapshot = await tracker.snapshot()

    assert snapshot == {
        "request_count": 0.0,
        "error_rate": 0.0,
        "latency_p95_ms": 0.0,
    }


@pytest.mark.asyncio
async def test_record_clamps_negative_duration_and_computes_metrics() -> None:
    tracker = KpiTracker(max_entries=100)

    await tracker.record(200, -7.0)
    await tracker.record(500, 30.0)
    await tracker.record(404, 10.0)
    await tracker.record(201, 50.0)

    snapshot = await tracker.snapshot()

    assert snapshot["request_count"] == 4.0
    assert snapshot["error_rate"] == 0.5
    assert snapshot["latency_p95_ms"] >= 0.0


@pytest.mark.asyncio
async def test_kpi_middleware_records_non_excluded_path() -> None:
    tracker = SimpleNamespace(record=AsyncMock())
    middleware = build_kpi_middleware(tracker, exclude_path="/metrics")
    request = SimpleNamespace(url=SimpleNamespace(path="/qa/answer"))

    async def call_next(_request):
        return Response(status_code=201)

    response = await middleware(request, call_next)

    assert response.status_code == 201
    tracker.record.assert_awaited_once()
    assert tracker.record.call_args.args[0] == 201


@pytest.mark.asyncio
async def test_kpi_middleware_skips_excluded_path() -> None:
    tracker = SimpleNamespace(record=AsyncMock())
    middleware = build_kpi_middleware(tracker, exclude_path="/metrics")
    request = SimpleNamespace(url=SimpleNamespace(path="/metrics"))

    async def call_next(_request):
        return Response(status_code=200)

    response = await middleware(request, call_next)

    assert response.status_code == 200
    tracker.record.assert_not_awaited()


@pytest.mark.asyncio
async def test_kpi_middleware_records_500_when_handler_raises() -> None:
    tracker = SimpleNamespace(record=AsyncMock())
    middleware = build_kpi_middleware(tracker, exclude_path="/metrics")
    request = SimpleNamespace(url=SimpleNamespace(path="/qa/answer"))

    async def call_next(_request):
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError):
        await middleware(request, call_next)

    tracker.record.assert_awaited_once()
    assert tracker.record.call_args.args[0] == 500
