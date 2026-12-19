"""
KPI tracker and its HTTP middleware factory.

Extracted from api.main so it can be swapped independently per client.
Replace KpiTracker with a Prometheus/Datadog adapter without touching main.py.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Callable

from fastapi import Request
from fastapi.responses import Response


class KpiTracker:
    """Rolling-window latency and error-rate tracker backed by in-process memory."""

    def __init__(self, max_entries: int = 200) -> None:
        self._events: deque[tuple[int, float]] = deque(maxlen=max(10, max_entries))
        self._lock = asyncio.Lock()

    async def record(self, status_code: int, duration_ms: float) -> None:
        async with self._lock:
            self._events.append((status_code, max(0.0, duration_ms)))

    async def snapshot(self) -> dict[str, float]:
        async with self._lock:
            events = list(self._events)

        if not events:
            return {
                "request_count": 0.0,
                "error_rate": 0.0,
                "latency_p95_ms": 0.0,
            }

        status_codes = [s for s, _ in events]
        durations = sorted(d for _, d in events)
        idx = max(0, min(len(durations) - 1, int(0.95 * len(durations)) - 1))

        errors = sum(1 for code in status_codes if code >= 400)
        return {
            "request_count": float(len(events)),
            "error_rate": errors / len(events),
            "latency_p95_ms": durations[idx],
        }


def build_kpi_middleware(tracker: KpiTracker, exclude_path: str = "/metrics") -> Callable:
    """Return an async HTTP middleware that records latency and status codes."""

    async def record_kpis(request: Request, call_next: Callable) -> Response:
        start = time.perf_counter()
        response: Response | None = None
        try:
            response = await call_next(request)
            return response
        finally:
            if request.url.path != exclude_path:
                duration_ms = (time.perf_counter() - start) * 1000.0
                code = response.status_code if response is not None else 500
                await tracker.record(code, duration_ms)

    return record_kpis
