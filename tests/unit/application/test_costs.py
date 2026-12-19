import pytest

from application.costs import estimate_llm_cost_usd


class TestEstimateLlmCostUsd:
    def test_returns_zero_when_tokens_missing(self):
        assert estimate_llm_cost_usd(None, 200, 0.005, 0.015) == 0.0
        assert estimate_llm_cost_usd(100, None, 0.005, 0.015) == 0.0

    def test_calculates_prompt_and_completion_cost(self):
        cost = estimate_llm_cost_usd(1000, 2000, 0.005, 0.015)

        assert cost == pytest.approx(0.035)