"""
CI Batch Evaluation Script

Runs the batch evaluator against the golden dataset and exits with
a non-zero status code if quality gates fail.

Usage:
    python scripts/run_batch_eval.py
    python scripts/run_batch_eval.py --dataset golden-v1 --sample 20

Designed to be called from CI:
    - GitHub Actions: `python scripts/run_batch_eval.py`
    - Exit 0 = quality gates passed (CI green)
    - Exit 1 = quality gates failed (CI red — block the merge)

This script uses the full container with real adapters.
For CI without real API keys, pass --dry-run to use stub scorers.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import logging
from pathlib import Path

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ci_eval")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run batch evaluation quality gate.")
    parser.add_argument(
        "--dataset",
        default="golden-v1",
        help="Dataset ID to evaluate against (default: golden-v1).",
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=None,
        help="Evaluate only N randomly sampled cases (default: all).",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=4,
        help="Max concurrent scoring tasks (default: 4).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use stub scorers that always return 1.0 (CI without API keys).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write JSON results to this file.",
    )
    return parser.parse_args()


async def run(args: argparse.Namespace) -> int:
    """Returns 0 on pass, 1 on quality gate failure."""
    # Add src to path for imports
    src_path = Path(__file__).parent.parent / "src"
    sys.path.insert(0, str(src_path))
    config_path = Path(__file__).parent.parent
    sys.path.insert(0, str(config_path))

    from config.container import init_container
    from config.settings import Settings
    from evaluation.batch_eval import BatchEvalRequest

    settings = Settings()
    container = init_container(settings)

    # In dry-run mode, override scorers with stubs that always return 1.0
    if args.dry_run:
        logger.info("DRY RUN: using stub scorers (all scores = 1.0)")
        _inject_stub_scorers(container)
    else:
        # Wire the live RAG pipeline so batch eval can generate answers for
        # dataset cases that have an empty generated_answer field.
        _inject_generate_fn(container, settings)

    use_case = container.batch_eval_use_case

    logger.info(
        "Starting eval | dataset=%s sample=%s concurrency=%d dry_run=%s",
        args.dataset, args.sample, args.concurrency, args.dry_run,
    )

    try:
        result = await use_case.execute(
            BatchEvalRequest(
                dataset_id=args.dataset,
                max_concurrency=args.concurrency,
                sample_size=args.sample,
            )
        )
    except ValueError as e:
        logger.error("Dataset not found: %s", e)
        return 1
    except Exception as e:
        logger.exception("Batch eval failed with unexpected error: %s", e)
        return 1

    # --- Report ---
    logger.info("=" * 60)
    logger.info("EVAL RESULTS: %s", result.dataset_name)
    logger.info("  Cases:    %d total | %d completed | %d failed",
                result.total_cases, result.completed, result.failed)
    logger.info("  Job ID:   %s", result.job_id)
    logger.info("  Scores:")
    for metric, score in result.average_scores.items():
        threshold = settings.eval_quality_thresholds.get(metric, "—")
        status_icon = "✓" if isinstance(threshold, float) and score >= threshold else "✗"
        logger.info("    %s %-30s %.4f  (threshold: %s)", status_icon, metric, score, threshold)
    logger.info("  Quality gate: %s", "PASSED ✓" if result.passed_quality_gate else "FAILED ✗")
    logger.info("=" * 60)

    # --- Write output file if requested ---
    if args.output:
        summary = {
            "job_id": result.job_id,
            "dataset_name": result.dataset_name,
            "total_cases": result.total_cases,
            "completed": result.completed,
            "failed": result.failed,
            "average_scores": result.average_scores,
            "passed_quality_gate": result.passed_quality_gate,
        }
        args.output.write_text(json.dumps(summary, indent=2))
        logger.info("Results written to %s", args.output)

    return 0 if result.passed_quality_gate else 1


def _inject_generate_fn(container, settings) -> None:
    """
    Rebuild batch_eval_use_case with a generate_answer_fn that:
    - When the EvalCase already has retrieved_context: calls the LLM directly
      with that context (tests generation quality against golden contexts).
    - When retrieved_context is also empty: calls the full RAG pipeline
      (retrieve + generate) to test the whole system.
    """
    import uuid
    from application.dtos import AnswerQuestionRequest
    from domain.entities import Query, RetrievedChunk, RetrievedContext
    from domain.exceptions import InsufficientContextError
    from domain.value_objects import RelevanceScore
    from evaluation.batch_eval import BatchEvaluationUseCase
    from evaluation.domain.eval_case import EvalCase

    llm = container.llm
    answer_use_case = container.answer_use_case
    trace_store = container.trace_store

    async def generate_answer_fn(case: EvalCase) -> tuple[str, str]:
        if case.retrieved_context.strip():
            # Use the dataset's pre-defined context — call LLM directly.
            query = Query(text=case.question)
            context = RetrievedContext(
                query=query,
                chunks=[
                    RetrievedChunk(
                        content=case.retrieved_context,
                        source_id="dataset-context",
                        relevance_score=RelevanceScore(1.0),
                    )
                ]
            )
            try:
                answer = await llm.generate(query, context, str(uuid.uuid4()))
                return answer.text, case.retrieved_context
            except Exception as exc:
                logger.warning("LLM generate failed for case %s: %s", case.trace_id, exc)
                return "", case.retrieved_context
        else:
            # No pre-defined context — run the full RAG pipeline.
            try:
                response = await answer_use_case.execute(
                    AnswerQuestionRequest(question=case.question)
                )
                trace = await trace_store.load(response.trace_id)
                context_text = trace.context.as_text() if trace else ""
                return response.answer_text, context_text
            except InsufficientContextError:
                logger.warning("Insufficient context for question: %r", case.question[:80])
                return "", ""

    container.batch_eval_use_case = BatchEvaluationUseCase(
        orchestrator=container.eval_orchestrator,
        dataset_store=container.dataset_store,
        eval_store=container.eval_store,
        quality_thresholds=settings.eval_quality_thresholds,
        generate_answer_fn=generate_answer_fn,
    )


def _inject_stub_scorers(container) -> None:
    """
    Replace real LLM scorers with deterministic stubs for CI without API keys.
    Only touches the eval orchestrator — the rest of the container is unchanged.
    """
    from unittest.mock import AsyncMock, MagicMock
    from evaluation.domain.eval_case import EvalScore
    from evaluation.orchestrator import EvalOrchestrator
    from config.settings import Settings

    def _make_stub(metric: str):
        s = MagicMock()
        s.metric_name = metric
        s.score = AsyncMock(
            return_value=EvalScore(metric_name=metric, value=1.0, scorer_id="stub-ci")
        )
        return s

    settings = Settings()
    stub_orchestrator = EvalOrchestrator(
        scorers=[_make_stub(m) for m in settings.eval_quality_thresholds],
        eval_store=container.eval_store,
        quality_thresholds=settings.eval_quality_thresholds,
    )

    # Rebuild the batch eval use case with stub orchestrator
    from evaluation.batch_eval import BatchEvaluationUseCase
    container.batch_eval_use_case = BatchEvaluationUseCase(
        orchestrator=stub_orchestrator,
        dataset_store=container.dataset_store,
        eval_store=container.eval_store,
        quality_thresholds=settings.eval_quality_thresholds,
        # No generate_answer_fn in dry-run: stub scorers don't need real answers.
    )


if __name__ == "__main__":
    args = parse_args()
    exit_code = asyncio.run(run(args))
    sys.exit(exit_code)
