/**
 * API client for the RAG backend.
 *
 * The client mirrors the FastAPI schemas in src/api/schemas/qa.py.
 */

import {
  readClientRuntimeSettings,
  type ClientRuntimeSettings,
} from "@/lib/runtime";

export const DEFAULT_API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const DEFAULT_API_KEY = process.env.NEXT_PUBLIC_API_KEY;
const DEFAULT_TENANT_ID = process.env.NEXT_PUBLIC_TENANT_ID;

export class ApiError extends Error {
  status: number;
  retryAfterSeconds?: number;

  constructor(message: string, status: number, retryAfterSeconds?: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export interface AnswerRequest {
  question: string;
  sessionId?: string;
  topK?: number;
  tenantId?: string;
}

export interface AnswerSource {
  source_id: string;
  relevance_score: number;
  excerpt: string;
}

export interface AnswerResponse {
  answer_text: string;
  trace_id: string;
  sources: AnswerSource[];
  model_identifier: string;
}

export interface FeedbackRequest {
  trace_id: string;
  rating: number;
  comment?: string;
  reviewer_id?: string;
  tenant_id?: string;
}

export interface FeedbackResponse {
  trace_id: string;
  accepted: boolean;
}

export interface IngestionRequest {
  content: string;
  source_uri: string;
  metadata?: Record<string, unknown>;
  tenantId?: string;
  projectId?: string;
}

export interface IngestionResponse {
  document_id: string;
  source_uri: string;
  chunk_count: number;
}

export interface HealthReadyResponse {
  status: string;
  checks: Record<string, boolean>;
  profile: string;
  retrieval_backend: string;
  trace_store_backend: string;
  trace_store_error?: string;
  rate_limiter_redis_error?: string;
}

export interface HealthVersionResponse {
  service: string;
  version: string;
  environment: string;
  assistant_profile: string;
  retrieval_backend: string;
  trace_store_backend: string;
}

export interface BackendStatusSnapshot {
  apiBase: string;
  ready?: HealthReadyResponse;
  version?: HealthVersionResponse;
  error?: string;
}

function resolveRuntimeSettings(): ClientRuntimeSettings {
  return readClientRuntimeSettings();
}

export function resolveApiBase(): string {
  return resolveRuntimeSettings().apiBase || DEFAULT_API_BASE;
}

function buildHeaders(apiKey?: string, tenantId?: string): Record<string, string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  const resolvedApiKey = apiKey || DEFAULT_API_KEY;
  const resolvedTenantId = tenantId || DEFAULT_TENANT_ID;

  if (resolvedApiKey) {
    headers["x-api-key"] = resolvedApiKey;
  }

  if (resolvedTenantId) {
    headers["x-tenant-id"] = resolvedTenantId;
  }

  return headers;
}

async function parseError(response: Response, fallback: string): Promise<string> {
  try {
    const payload = (await response.json()) as { detail?: string };
    if (typeof payload.detail === "string" && payload.detail.trim()) {
      return payload.detail;
    }
  } catch {
    // Ignore JSON parse errors and fall back to the generic message.
  }

  return fallback;
}

export async function askQuestion(
  request: AnswerRequest,
  apiKey?: string
): Promise<AnswerResponse> {
  const runtime = resolveRuntimeSettings();
  const response = await fetch(`${resolveApiBase()}/qa/answer`, {
    method: "POST",
    headers: buildHeaders(apiKey || runtime.apiKey, request.tenantId || runtime.tenantId),
    body: JSON.stringify({
      question: request.question,
      session_id: request.sessionId,
      top_k: request.topK,
    }),
  });

  if (!response.ok) {
    if (response.status === 429) {
      const retryAfterHeader = response.headers.get("Retry-After");
      const retryAfterSeconds = retryAfterHeader ? Number.parseInt(retryAfterHeader, 10) : undefined;
      throw new ApiError("Rate limit exceeded", response.status, retryAfterSeconds);
    }
    if (response.status === 401) {
      throw new ApiError("Unauthorized", response.status);
    }
    throw new ApiError(await parseError(response, "Failed to get answer"), response.status);
  }

  return response.json();
}

export async function submitFeedback(
  request: FeedbackRequest,
  apiKey?: string
): Promise<FeedbackResponse> {
  const runtime = resolveRuntimeSettings();
  const response = await fetch(`${resolveApiBase()}/qa/feedback`, {
    method: "POST",
    headers: buildHeaders(apiKey || runtime.apiKey, request.tenant_id || runtime.tenantId),
    body: JSON.stringify(request),
  });

  if (!response.ok) {
    throw new ApiError(await parseError(response, "Failed to submit feedback"), response.status);
  }

  return response.json();
}

export async function ingestDocument(
  request: IngestionRequest,
  apiKey?: string
): Promise<IngestionResponse> {
  const runtime = resolveRuntimeSettings();
  const response = await fetch(`${resolveApiBase()}/ingestion/documents`, {
    method: "POST",
    headers: {
      ...buildHeaders(apiKey || runtime.apiKey, request.tenantId || runtime.tenantId),
      ...(request.projectId ? { "x-project-id": request.projectId } : {}),
    },
    body: JSON.stringify({
      content: request.content,
      source_uri: request.source_uri,
      metadata: request.metadata || {},
    }),
  });

  if (!response.ok) {
    if (response.status === 401) {
      throw new ApiError("Unauthorized", response.status);
    }
    if (response.status === 403) {
      throw new ApiError(await parseError(response, "Ingestion forbidden"), response.status);
    }
    throw new ApiError(await parseError(response, "Failed to ingest document"), response.status);
  }

  return response.json();
}

export async function fetchBackendStatus(): Promise<BackendStatusSnapshot> {
  const apiBase = resolveApiBase();

  const [readyResult, versionResult] = await Promise.allSettled([
    fetch(`${apiBase}/health/ready`),
    fetch(`${apiBase}/health/version`),
  ]);

  const snapshot: BackendStatusSnapshot = { apiBase };

  if (readyResult.status === "fulfilled") {
    try {
      snapshot.ready = (await readyResult.value.json()) as HealthReadyResponse;
    } catch (error) {
      snapshot.error = error instanceof Error ? error.message : "Unable to parse readiness payload.";
    }
  } else {
    snapshot.error = readyResult.reason instanceof Error ? readyResult.reason.message : "Backend readiness check failed.";
  }

  if (versionResult.status === "fulfilled") {
    try {
      snapshot.version = (await versionResult.value.json()) as HealthVersionResponse;
    } catch {
      // Ignore version parse failures; readiness is the critical signal.
    }
  }

  return snapshot;
}
