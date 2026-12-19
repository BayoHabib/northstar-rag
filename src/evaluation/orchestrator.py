"""
EvalOrchestrator

The central coordinator of the evaluation subsystem.
It runs all configured scorers against an EvalCase,
aggregates results, applies quality gates, and emits an event.

This is in-house code. It does not import Phoenix, MLflow, or any
external eval framework. Those are adapters injected via ScorerPort.

Design decisions:
- Scorers run concurrently (asyncio.gather) for performance.
- A scorer failure is logged and treated as a missing score — it does
  not abort the entire evaluation of a case. This is intentional:
  a flaky scorer should not invalidate all other metrics.
- Quality gate thresholds are injected, not hardcoded.
"""

from __future__ import annotations

import asyncio
import logging

from evaluation.domain.eval_case import EvalCase, EvalResult, EvalScore
from evaluation.ports.scorer import EvalStorePort, ScorerPort

logger = logging.getLogger(__name__)


class EvalOrchestrator:
    """
    Runs all scorers concurrently against a case and stores the result.

    Usage:
        orchestrator = EvalOrchestrator(
            scorers=[faithfulness_scorer, relevance_scorer, coherence_scorer],
            eval_store=postgres_eval_store,
            quality_thresholds={"faithfulness": 0.7, "answer_relevance": 0.6},
        )
        result = await orchestrator.evaluate(case)
    """

    def __init__(
        self,
        scorers: list[ScorerPort],
        eval_store: EvalStorePort,
        quality_thresholds: dict[str, float] | None = None,
    ) -> None:
        self._scorers = scorers
        self._eval_store = eval_store
        self._thresholds = quality_thresholds or {}

        if not scorers:
            logger.warning("EvalOrchestrator initialized with no scorers.")

    async def evaluate(self, case: EvalCase) -> EvalResult:
        """
        Score a case, persist the result, and return it.
        Concurrent scorer execution; individual failures are tolerated.
        """
        scores = await self._run_scorers(case)

        result = EvalResult(case=case, scores=scores)
        await self._eval_store.save_result(result)

        passed = result.passed_quality_gate(self._thresholds)
        if not passed:
            logger.warning(
                "Quality gate FAILED for trace_id=%s | scores=%s | thresholds=%s",
                case.trace_id,
                {k: v.value for k, v in scores.items()},
                self._thresholds,
            )

        return result

    async def _run_scorers(self, case: EvalCase) -> dict[str, EvalScore]:
        """
        Run all scorers concurrently. Failures are caught individually.
        Returns a dict of metric_name → EvalScore (only successful ones).
        """
        tasks = [self._run_one_scorer(scorer, case) for scorer in self._scorers]
        outcomes = await asyncio.gather(*tasks, return_exceptions=True)

        scores: dict[str, EvalScore] = {}
        for scorer, outcome in zip(self._scorers, outcomes):
            if isinstance(outcome, Exception):
                logger.error(
                    "Scorer '%s' failed for trace_id=%s: %s",
                    scorer.metric_name,
                    case.trace_id,
                    outcome,
                    exc_info=outcome,
                )
            elif outcome is not None:
                scores[outcome.metric_name] = outcome

        return scores

    @staticmethod
    async def _run_one_scorer(
        scorer: ScorerPort,
        case: EvalCase,
    ) -> EvalScore | None:
        return await scorer.score(case)
