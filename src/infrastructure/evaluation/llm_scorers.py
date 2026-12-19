"""
LLM-as-Judge Faithfulness Scorer

Implements ScorerPort using an LLM to evaluate whether the generated
answer is faithful to (grounded in) the retrieved context.

This is a common and powerful evaluation technique:
- No ground truth required.
- Catches hallucinations where the model goes beyond the context.
- Score in [0, 1]: 1 = fully faithful, 0 = completely hallucinated.

The scorer uses its own LLM call — separate from the generation adapter —
so it can use a different model (e.g., GPT-4o for eval even if generation
uses a cheaper model).

Faithfulness is one of the canonical RAG evaluation metrics:
  - Faithfulness (does the answer stick to the context?)
  - Answer Relevance (does the answer address the question?)
  - Context Relevance (does the context address the question?)
"""

from __future__ import annotations

import json
import logging
import re

from evaluation.domain.eval_case import EvalCase, EvalScore

logger = logging.getLogger(__name__)

try:
    from openai import AsyncOpenAI
except ImportError as e:
    raise ImportError("openai package required for LLMFaithfulnessScorer") from e


_FAITHFULNESS_PROMPT = """You are an expert evaluator assessing whether an AI assistant's answer
is faithful to the provided context (i.e., does not contain information not present in the context).

Context:
{context}

Question:
{question}

Answer:
{answer}

Evaluate faithfulness on a scale from 0 to 1:
- 1.0: Every claim in the answer is directly supported by the context.
- 0.7: Most claims are supported; minor unsupported details present.
- 0.4: Answer mixes context-grounded and hallucinated content.
- 0.0: Answer is entirely fabricated or contradicts the context.

Respond ONLY with a JSON object in this exact format:
{{"score": <float between 0 and 1>, "explanation": "<one sentence>"}}"""


class LLMFaithfulnessScorer:
    """
    ScorerPort implementation: measures answer faithfulness to retrieved context.

    Uses an LLM judge. The judge model can differ from the generation model.
    """

    metric_name: str = "faithfulness"

    def __init__(
        self,
        client: AsyncOpenAI,
        judge_model: str = "gpt-4o",
        temperature: float = 0.0,
    ) -> None:
        self._client = client
        self._judge_model = judge_model
        self._temperature = temperature

    async def score(self, case: EvalCase) -> EvalScore:
        prompt = _FAITHFULNESS_PROMPT.format(
            context=case.retrieved_context or "(no context provided)",
            question=case.question,
            answer=case.generated_answer,
        )

        try:
            response = await self._client.chat.completions.create(
                model=self._judge_model,
                temperature=self._temperature,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content or "{}"
            parsed = json.loads(raw)
            score_value = float(parsed.get("score", 0.0))
            explanation = str(parsed.get("explanation", ""))

        except json.JSONDecodeError as e:
            logger.warning("Faithfulness scorer: JSON parse failed: %s", e)
            score_value = 0.0
            explanation = "Scorer parse error"
        except Exception as e:
            logger.error("Faithfulness scorer: LLM call failed: %s", e)
            raise

        # Clamp to [0, 1] — the model can occasionally drift slightly outside
        score_value = max(0.0, min(1.0, score_value))

        return EvalScore(
            metric_name=self.metric_name,
            value=score_value,
            explanation=explanation,
            scorer_id=f"llm-judge/{self._judge_model}",
        )


class LLMAnswerRelevanceScorer:
    """
    ScorerPort implementation: measures whether the answer addresses the question.

    Complementary to faithfulness:
    - Faithfulness: does the answer stay within the context?
    - Answer relevance: does the answer actually address what was asked?

    An answer can be faithful but irrelevant (correct facts, wrong topic).
    """

    metric_name: str = "answer_relevance"

    def __init__(
        self,
        client: AsyncOpenAI,
        judge_model: str = "gpt-4o",
        temperature: float = 0.0,
    ) -> None:
        self._client = client
        self._judge_model = judge_model
        self._temperature = temperature

    async def score(self, case: EvalCase) -> EvalScore:
        prompt = f"""You are evaluating whether an AI assistant's answer directly addresses the question asked.

Question: {case.question}
Answer: {case.generated_answer}

Score from 0 to 1:
- 1.0: Answer directly and completely addresses the question.
- 0.5: Answer partially addresses the question.
- 0.0: Answer does not address the question at all.

Respond ONLY with JSON: {{"score": <float>, "explanation": "<one sentence>"}}"""

        try:
            response = await self._client.chat.completions.create(
                model=self._judge_model,
                temperature=self._temperature,
                messages=[{"role": "user", "content": prompt}],
                response_format={"type": "json_object"},
            )
            raw = response.choices[0].message.content or "{}"
            parsed = json.loads(raw)
            score_value = max(0.0, min(1.0, float(parsed.get("score", 0.0))))
            explanation = str(parsed.get("explanation", ""))

        except Exception as e:
            logger.error("AnswerRelevance scorer failed: %s", e)
            raise

        return EvalScore(
            metric_name=self.metric_name,
            value=score_value,
            explanation=explanation,
            scorer_id=f"llm-judge/{self._judge_model}",
        )


class HeuristicContextRecallScorer:
    """
    ScorerPort implementation: lightweight heuristic scorer.

    Checks what fraction of retrieved source_ids appear in some
    reference metadata. Fast and deterministic — no LLM call.
    Useful as a sanity check and for CI pipelines where LLM calls are expensive.

    Not a replacement for semantic scorers — use both.
    """

    metric_name: str = "context_source_coverage"

    async def score(self, case: EvalCase) -> EvalScore:
        if not case.source_ids:
            return EvalScore(
                metric_name=self.metric_name,
                value=0.0,
                explanation="No source IDs in case.",
                scorer_id="heuristic/source_coverage",
            )

        # Heuristic: score is 1.0 if context is non-empty, 0.0 if empty.
        # Can be replaced with overlap-based scoring against a reference set.
        has_context = bool(case.retrieved_context and case.retrieved_context.strip())
        value = 1.0 if has_context else 0.0

        return EvalScore(
            metric_name=self.metric_name,
            value=value,
            explanation="Context is present." if has_context else "Context is empty.",
            scorer_id="heuristic/source_coverage",
        )
