"""
Evaluation domain objects.

The evaluation subsystem has its own domain model, separate from the
main Q&A domain. This separation is intentional:

- EvalCase is not GeneratedAnswer. It may contain expected answers,
  golden references, and multiple scoring dimensions.
- EvalDataset is a curated collection of cases with provenance.
- EvalResult carries per-metric scores and a quality gate decision.

These objects are stable regardless of whether you use Phoenix, MLflow,
Ragas, or a custom LLM-as-judge for scoring.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import uuid


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Core eval objects
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class EvalCase:
    """
    A single evaluation unit.

    Contains everything a scorer needs:
    - The original question.
    - The answer that was generated.
    - The context that was retrieved (what the model saw).
    - Optionally, a reference/golden answer for comparison-based metrics.
    """

    trace_id: str
    question: str
    generated_answer: str
    retrieved_context: str           # text of the chunks used
    reference_answer: Optional[str] = None    # for faithfulness vs. ground truth
    source_ids: list[str] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))


@dataclass(frozen=True)
class EvalScore:
    """
    The output of a single scorer for a single metric.
    value is in [0, 1] by convention.
    explanation carries the scorer's reasoning (important for LLM-as-judge scorers).
    """

    metric_name: str
    value: float
    explanation: str = ""
    scorer_id: str = ""              # which scorer/model produced this

    def __post_init__(self) -> None:
        if not (0.0 <= self.value <= 1.0):
            raise ValueError(
                f"EvalScore value must be in [0, 1], got {self.value} "
                f"for metric '{self.metric_name}'"
            )


@dataclass
class EvalResult:
    """
    The aggregated outcome of running all scorers on a single EvalCase.

    passed_quality_gate is derived from the configured thresholds.
    It is the signal used for CI regression checks.
    """

    case: EvalCase
    scores: dict[str, EvalScore]    # metric_name → score
    evaluated_at: datetime = field(default_factory=_utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def score(self, metric_name: str) -> Optional[float]:
        result = self.scores.get(metric_name)
        return result.value if result else None

    def passed_quality_gate(self, thresholds: dict[str, float]) -> bool:
        """
        Returns True if all configured metrics meet their minimum thresholds.
        Thresholds are injected (from config), not hardcoded here.
        """
        for metric, threshold in thresholds.items():
            score = self.score(metric)
            if score is None or score < threshold:
                return False
        return True

    def as_flat_dict(self) -> dict:
        """Serialization helper for eval stores and reporting."""
        return {
            "eval_result_id": self.id,
            "trace_id": self.case.trace_id,
            "question": self.case.question,
            "evaluated_at": self.evaluated_at.isoformat(),
            **{
                f"score_{metric}": s.value
                for metric, s in self.scores.items()
            },
        }


# ---------------------------------------------------------------------------
# Dataset
# ---------------------------------------------------------------------------


@dataclass
class EvalDataset:
    """
    A versioned collection of eval cases.

    Datasets are curated by humans (golden Q&A pairs) or
    sampled from production traces. Both have their role:
    - Golden datasets: regression checks (don't get worse)
    - Sampled datasets: distribution checks (stay calibrated to real usage)
    """

    name: str
    cases: list[EvalCase]
    version: str = "1.0.0"
    description: str = ""
    created_at: datetime = field(default_factory=_utcnow)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def __len__(self) -> int:
        return len(self.cases)

    def sample(self, n: int) -> "EvalDataset":
        import random
        sampled = random.sample(self.cases, min(n, len(self.cases)))
        return EvalDataset(
            name=f"{self.name}_sample_{n}",
            cases=sampled,
            version=self.version,
        )


# ---------------------------------------------------------------------------
# Batch job tracking
# ---------------------------------------------------------------------------


@dataclass
class BatchEvalJob:
    """Tracks the lifecycle of a batch evaluation run."""

    dataset_id: str
    dataset_name: str
    total_cases: int
    completed_cases: int = 0
    failed_cases: int = 0
    results: list[EvalResult] = field(default_factory=list)
    started_at: datetime = field(default_factory=_utcnow)
    finished_at: Optional[datetime] = None
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    @property
    def is_complete(self) -> bool:
        return (self.completed_cases + self.failed_cases) >= self.total_cases

    @property
    def success_rate(self) -> float:
        if self.total_cases == 0:
            return 0.0
        return self.completed_cases / self.total_cases

    def average_score(self, metric_name: str) -> Optional[float]:
        values = [
            r.score(metric_name)
            for r in self.results
            if r.score(metric_name) is not None
        ]
        return sum(values) / len(values) if values else None
