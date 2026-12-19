"""
API key authentication middleware factory.

Extracted from api.main so the auth strategy can be swapped independently per client.
Replace build_auth_middleware with a JWT or OAuth2 variant without touching main.py.
"""

from __future__ import annotations

import hmac
from typing import Callable

from fastapi import Request, status
from fastapi.responses import JSONResponse

from api.middleware.rate_limiter import InMemoryRateLimiter, SCOPE_QA, SCOPE_INGESTION, SCOPE_EVALUATION
from api.prometheus_metrics import RAG_RATE_LIMIT_HITS_TOTAL

# Paths that never require authentication.
_BASE_EXEMPT_PATHS: frozenset[str] = frozenset({
    "/health",
    "/health/live",
    "/health/ready",
    "/health/version",
    "/metrics/prometheus",
})


def is_auth_exempt(path: str, extra_exempt: frozenset[str] | set[str] = frozenset()) -> bool:
    """Return True if the path should bypass authentication."""
    return (
        path in _BASE_EXEMPT_PATHS
        or path in extra_exempt
        or path in {"/docs", "/redoc", "/openapi.json"}
        or path.startswith("/docs/")
        or path.startswith("/redoc/")
    )


def scope_for_path(path: str) -> str | None:
    """Return the required scope for the given URL path, or None for public paths."""
    if path.startswith("/qa"):
        return SCOPE_QA
    if path.startswith("/ingestion"):
        return SCOPE_INGESTION
    if path.startswith("/evaluation"):
        return SCOPE_EVALUATION
    return None


def build_auth_middleware(
    key_scopes: dict[str, set[str]],
    rate_limiter: InMemoryRateLimiter | None,
    rate_limit_window_seconds: int,
    extra_exempt_paths: set[str] | frozenset[str] = frozenset(),
    expected_tenant_id: str | None = None,
    tenant_header_name: str = "x-tenant-id",
    key_roles: dict[str, str] | None = None,
) -> Callable:
    """Return an async HTTP middleware that enforces API-key auth and rate limiting.

    Parameters
    ----------
    key_scopes:
        Mapping of raw API key → set of granted scopes.
    rate_limiter:
        Optional in-memory rate limiter.  Pass None to disable rate limiting.
    rate_limit_window_seconds:
        Used in the ``Retry-After`` response header when a 429 is returned.
    extra_exempt_paths:
        Additional paths that bypass authentication (e.g. ``/docs``, ``/redoc``).
    """
    _exempt = frozenset(extra_exempt_paths)
    _key_roles = key_roles or {}

    async def api_key_auth(request: Request, call_next: Callable) -> JSONResponse:
        if request.method == "OPTIONS":
            return await call_next(request)

        if is_auth_exempt(request.url.path, _exempt):
            return await call_next(request)

        provided = request.headers.get("x-api-key", "")
        granted_scopes: set[str] | None = None
        for key_value, scopes in key_scopes.items():
            if hmac.compare_digest(provided, key_value):
                granted_scopes = scopes
                break

        if granted_scopes is None:
            return JSONResponse(
                status_code=status.HTTP_401_UNAUTHORIZED,
                content={"detail": "Invalid or missing API key."},
            )

        provided_tenant_id = request.headers.get(tenant_header_name, "").strip()
        if expected_tenant_id is not None:
            if not provided_tenant_id:
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": f"Missing required tenant header '{tenant_header_name}'."},
                )
            if not hmac.compare_digest(provided_tenant_id, expected_tenant_id):
                return JSONResponse(
                    status_code=status.HTTP_403_FORBIDDEN,
                    content={"detail": "Tenant mismatch for provided API key."},
                )

        # Attach auth context for downstream use-cases (RBAC/resource-aware roadmap).
        request.state.auth_scopes = set(granted_scopes)
        request.state.auth_role = _key_roles.get(provided)
        request.state.tenant_id = provided_tenant_id or expected_tenant_id

        required_scope = scope_for_path(request.url.path)
        if required_scope is not None and required_scope not in granted_scopes:
            return JSONResponse(
                status_code=status.HTTP_403_FORBIDDEN,
                content={"detail": "API key does not have required scope."},
            )

        if (
            required_scope is not None
            and rate_limiter is not None
            and not await rate_limiter.allow(provided, required_scope)
        ):
            metric_tenant = (provided_tenant_id or expected_tenant_id or "none").strip() or "none"
            RAG_RATE_LIMIT_HITS_TOTAL.labels(scope=required_scope, tenant=metric_tenant).inc()
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"detail": "Rate limit exceeded for API scope."},
                headers={"Retry-After": str(rate_limit_window_seconds)},
            )

        return await call_next(request)

    return api_key_auth
