from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from api.runtime_metrics import build_metrics_payload


def register_system_routes(app: FastAPI, settings: Any) -> None:
    # Health check (no auth, no dependencies)
    @app.get("/health", tags=["System"], include_in_schema=False)
    async def health() -> dict:
        return {"status": "ok", "service": settings.service_name}

    @app.get("/health/live", tags=["System"], include_in_schema=False)
    async def health_live() -> dict:
        return {"status": "alive", "service": settings.service_name}

    @app.get("/health/ready", tags=["System"], include_in_schema=False)
    async def health_ready(request: Request) -> JSONResponse:
        result = await request.app.state.container.readiness()
        status_code = (
            status.HTTP_200_OK
            if result["status"] == "ready"
            else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return JSONResponse(status_code=status_code, content=result)

    @app.get("/health/version", tags=["System"], include_in_schema=False)
    async def health_version() -> dict:
        return {
            "service": settings.service_name,
            "version": "0.1.0",
            "environment": settings.app_env,
            "assistant_profile": app.state.container.profile.name,
            "retrieval_backend": settings.retrieval_backend,
            "trace_store_backend": settings.trace_store_backend,
        }

    @app.get("/metrics", tags=["System"], include_in_schema=False)
    async def metrics(request: Request) -> dict:
        return await build_metrics_payload(request.app.state.container, settings)