from __future__ import annotations


def estimate_llm_cost_usd(
    prompt_tokens: int | None,
    completion_tokens: int | None,
    prompt_rate_per_1k: float,
    completion_rate_per_1k: float,
) -> float:
    if prompt_tokens is None or completion_tokens is None:
        return 0.0

    return (prompt_tokens / 1000.0) * prompt_rate_per_1k + (
        completion_tokens / 1000.0
    ) * completion_rate_per_1k