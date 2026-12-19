"""
Gemini LLM-as-Judge Scorers

Mirrors llm_scorers.py but uses the Google Gen AI SDK instead of OpenAI.
Enables evaluation without an OPENAI_API_KEY when GEMINI_API_KEY is available.
"""

from __future__ import annotations

import json
import logging

from evaluation.domain.eval_case import EvalCase, EvalScore

logger = logging.getLogger(__name__)

try:
    from google import genai
    from google.genai import types
except ImportError as e:
    raise ImportError("google-genai package required for GeminiLLM scorers") from e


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


class GeminiFaithfulnessScorer:
    """ScorerPort implementation using Gemini as the judge LLM."""

    metric_name: str = "faithfulness"

    def __init__(
        self,
        client: genai.Client,
        judge_model: str = "gemini-2.5-flash",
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
            response = await self._client.aio.models.generate_content(
                model=self._judge_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=self._temperature,
                    response_mime_type="application/json",
                ),
            )
            raw = response.text or "{}"
            parsed = json.loads(raw)
            score_value = float(parsed.get("score", 0.0))
            explanation = str(parsed.get("explanation", ""))
        except json.JSONDecodeError as e:
            logger.warning("GeminiFaithfulnessScorer: JSON parse failed: %s", e)
            score_value = 0.0
            explanation = "Scorer parse error"
        except Exception as e:
            logger.error("GeminiFaithfulnessScorer: LLM call failed: %s", e)
            raise

        score_value = max(0.0, min(1.0, score_value))

        return EvalScore(
            metric_name=self.metric_name,
            value=score_value,
            explanation=explanation,
            scorer_id=f"llm-judge/{self._judge_model}",
        )


class GeminiAnswerRelevanceScorer:
    """ScorerPort implementation: measures whether the answer addresses the question."""

    metric_name: str = "answer_relevance"

    def __init__(
        self,
        client: genai.Client,
        judge_model: str = "gemini-2.5-flash",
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
            response = await self._client.aio.models.generate_content(
                model=self._judge_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=self._temperature,
                    response_mime_type="application/json",
                ),
            )
            raw = response.text or "{}"
            parsed = json.loads(raw)
            score_value = max(0.0, min(1.0, float(parsed.get("score", 0.0))))
            explanation = str(parsed.get("explanation", ""))
        except Exception as e:
            logger.error("GeminiAnswerRelevanceScorer failed: %s", e)
            raise

        return EvalScore(
            metric_name=self.metric_name,
            value=score_value,
            explanation=explanation,
            scorer_id=f"llm-judge/{self._judge_model}",
        )
