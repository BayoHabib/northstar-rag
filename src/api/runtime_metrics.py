from __future__ import annotations

from typing import Any

from prometheus_client import REGISTRY

from application.costs import estimate_llm_cost_usd


async def _list_all_traces(trace_store, batch_size: int) -> list:
    traces = []
    offset = 0

    while True:
        batch = await trace_store.list_traces(limit=batch_size, offset=offset)
        if not batch:
            break

        traces.extend(batch)
        if len(batch) < batch_size:
            break

        offset += batch_size

    return traces


def _summarize_trace_costs(
    traces: list,
    prompt_rate: float,
    completion_rate: float,
) -> tuple[float, int, int, int]:
    total_cost = 0.0
    traces_with_tokens = 0
    traces_with_context = 0
    total_sources = 0

    for trace in traces:
        chunk_count = len(trace.context.chunks)
        total_sources += chunk_count
        if chunk_count > 0:
            traces_with_context += 1

        prompt_tokens = trace.prompt_tokens.value if trace.prompt_tokens else None
        completion_tokens = trace.completion_tokens.value if trace.completion_tokens else None
        if prompt_tokens is None or completion_tokens is None:
            continue

        traces_with_tokens += 1
        total_cost += estimate_llm_cost_usd(
            prompt_tokens,
            completion_tokens,
            prompt_rate,
            completion_rate,
        )

    return total_cost, traces_with_tokens, traces_with_context, total_sources


def _histogram_quantile(q: float, cumulative_buckets: dict[float, float]) -> float:
    if not cumulative_buckets:
        return 0.0

    buckets = sorted(cumulative_buckets.items(), key=lambda item: item[0])
    total_count = buckets[-1][1]
    if total_count <= 0:
        return 0.0

    target = q * total_count
    prev_upper = 0.0
    prev_count = 0.0

    for upper, count in buckets:
        if count >= target:
            bucket_count = count - prev_count
            if bucket_count <= 0:
                return prev_upper
            if upper == float("inf"):
                return prev_upper
            fraction = (target - prev_count) / bucket_count
            return prev_upper + (upper - prev_upper) * fraction
        prev_upper = upper
        prev_count = count

    return prev_upper


def prometheus_runtime_snapshot() -> dict[str, float]:
    request_count = 0.0
    error_count = 0.0
    duration_buckets: dict[float, float] = {}
    excluded_handlers = {"/metrics", "/metrics/prometheus"}

    for metric in REGISTRY.collect():
        if metric.name == "http_requests_total":
            for sample in metric.samples:
                if sample.name != "http_requests_total":
                    continue
                handler = sample.labels.get("handler", "")
                if handler in excluded_handlers:
                    continue
                status_raw = sample.labels.get("status")
                if status_raw is None:
                    continue
                try:
                    status_code = int(status_raw)
                except ValueError:
                    continue

                value = float(sample.value)
                request_count += value
                if status_code >= 400:
                    error_count += value

        if metric.name == "http_request_duration_seconds":
            for sample in metric.samples:
                if sample.name != "http_request_duration_seconds_bucket":
                    continue
                handler = sample.labels.get("handler", "")
                if handler in excluded_handlers:
                    continue
                le_raw = sample.labels.get("le")
                if le_raw is None:
                    continue

                upper = float("inf") if le_raw == "+Inf" else float(le_raw)
                duration_buckets[upper] = duration_buckets.get(upper, 0.0) + float(sample.value)

    latency_p95_seconds = _histogram_quantile(0.95, duration_buckets)
    error_rate = (error_count / request_count) if request_count else 0.0
    return {
        "request_count": request_count,
        "error_rate": error_rate,
        "latency_p95_ms": latency_p95_seconds * 1000.0,
    }


async def build_metrics_payload(container: Any, settings: Any) -> dict[str, Any]:
    runtime = prometheus_runtime_snapshot()

    recent_traces = await container.trace_store.list_traces(
        limit=settings.metrics_window_size,
        offset=0,
    )
    all_traces = await _list_all_traces(
        container.trace_store,
        settings.metrics_window_size,
    )

    prompt_rate = settings.llm_prompt_token_cost_per_1k
    completion_rate = settings.llm_completion_token_cost_per_1k

    window_cost, traces_with_tokens, traces_with_context, total_sources = _summarize_trace_costs(
        recent_traces,
        prompt_rate,
        completion_rate,
    )
    cumulative_persisted_cost, _, _, _ = _summarize_trace_costs(
        all_traces,
        prompt_rate,
        completion_rate,
    )

    trace_count = len(recent_traces)
    avg_cost = window_cost / traces_with_tokens if traces_with_tokens else 0.0
    grounded_rate = traces_with_context / trace_count if trace_count else 0.0
    avg_sources = total_sources / trace_count if trace_count else 0.0

    return {
        "latency_p95_ms": round(runtime["latency_p95_ms"], 3),
        "error_rate": round(runtime["error_rate"], 4),
        "request_count": int(round(runtime["request_count"])),
        "cost_per_request_usd": round(avg_cost, 6),
        "cost_cumulative_usd_persisted": round(cumulative_persisted_cost, 6),
        "cost_window_usd": round(window_cost, 6),
        "quality_rag": {
            "grounded_context_rate": round(grounded_rate, 4),
            "avg_sources_per_answer": round(avg_sources, 3),
        },
    }