from __future__ import annotations

from dataclasses import dataclass

from fastapi import HTTPException, Request, status


@dataclass(frozen=True)
class AuthContext:
    scopes: set[str]
    tenant_id: str | None
    role: str | None


def _normalized_set(values: list[str]) -> set[str]:
    return {value.strip() for value in values if value and value.strip()}


def enforce_ingestion_project_access(
    request: Request,
    metadata: dict,
) -> tuple[dict, str | None]:
    settings = request.app.state.container.settings
    if not settings.api_resource_enforcement_enabled:
        return metadata, None

    project_header_name = settings.api_project_header_name
    project_id = request.headers.get(project_header_name, "").strip()
    if not project_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Missing required project header '{project_header_name}'.",
        )

    allowed_projects = _normalized_set(settings.api_allowed_project_ids)
    if allowed_projects and project_id not in allowed_projects:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Project is not allowed for ingestion.",
        )

    merged = dict(metadata)
    merged.setdefault("project_id", project_id)
    return merged, project_id


def enforce_evaluation_dataset_access(request: Request, dataset_id: str) -> None:
    settings = request.app.state.container.settings
    if not settings.api_resource_enforcement_enabled:
        return

    allowed_datasets = _normalized_set(settings.api_allowed_eval_dataset_ids)
    if allowed_datasets and dataset_id not in allowed_datasets:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Dataset is not allowed for evaluation.",
        )
