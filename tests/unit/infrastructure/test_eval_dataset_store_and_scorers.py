from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from evaluation.domain.eval_case import EvalCase, EvalDataset
from infrastructure.evaluation.json_dataset_store import JsonFileDatasetStore
from infrastructure.evaluation.llm_scorers import (
    HeuristicContextRecallScorer,
    LLMAnswerRelevanceScorer,
    LLMFaithfulnessScorer,
)


def _make_case() -> EvalCase:
    return EvalCase(
        trace_id="trace-1",
        question="What is the return policy?",
        generated_answer="You can return items within 30 days.",
        retrieved_context="Returns are accepted within 30 days of delivery.",
        reference_answer="30-day returns",
        source_ids=["policy-returns"],
        metadata={"profile": "support_assistant"},
    )


def _openai_response(payload: dict[str, object]) -> SimpleNamespace:
    return SimpleNamespace(
        choices=[
            SimpleNamespace(
                message=SimpleNamespace(content=json.dumps(payload))
            )
        ]
    )


class TestJsonFileDatasetStore:
    @pytest.mark.asyncio
    async def test_save_load_and_list_round_trip(self, tmp_path: Path):
        store = JsonFileDatasetStore(tmp_path)
        dataset = EvalDataset(
            id="golden-v1",
            name="Golden dataset",
            version="1.2.0",
            description="Hand-curated",
            cases=[_make_case()],
        )

        await store.save(dataset)

        loaded = await store.load("golden-v1")
        listed = await store.list_datasets()

        assert loaded is not None
        assert loaded.id == "golden-v1"
        assert loaded.name == "Golden dataset"
        assert loaded.version == "1.2.0"
        assert len(loaded.cases) == 1
        assert loaded.cases[0].metadata["profile"] == "support_assistant"
        assert listed == [
            {
                "id": "golden-v1",
                "name": "Golden dataset",
                "version": "1.2.0",
                "case_count": 1,
            }
        ]

    @pytest.mark.asyncio
    async def test_load_missing_dataset_returns_none(self, tmp_path: Path):
        store = JsonFileDatasetStore(tmp_path)
        assert await store.load("missing") is None

    @pytest.mark.asyncio
    async def test_load_invalid_json_returns_none_and_list_skips_broken_files(self, tmp_path: Path):
        broken = tmp_path / "broken.json"
        broken.write_text("{not json", encoding="utf-8")

        valid = tmp_path / "valid.json"
        valid.write_text(
            json.dumps({"id": "valid", "name": "Valid", "version": "1.0.0", "cases": []}),
            encoding="utf-8",
        )

        store = JsonFileDatasetStore(tmp_path)

        assert await store.load("broken") is None
        assert await store.list_datasets() == [
            {"id": "valid", "name": "Valid", "version": "1.0.0", "case_count": 0}
        ]


class TestLLMScorers:
    @pytest.mark.asyncio
    async def test_faithfulness_scorer_parses_json_and_clamps_score(self):
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            return_value=_openai_response({"score": 1.4, "explanation": "Grounded."})
        )

        scorer = LLMFaithfulnessScorer(client=client, judge_model="gpt-4o-mini")
        result = await scorer.score(_make_case())

        assert result.metric_name == "faithfulness"
        assert result.value == 1.0
        assert result.explanation == "Grounded."
        assert result.scorer_id == "llm-judge/gpt-4o-mini"
        kwargs = client.chat.completions.create.call_args.kwargs
        assert kwargs["response_format"] == {"type": "json_object"}
        assert "Returns are accepted within 30 days" in kwargs["messages"][0]["content"]

    @pytest.mark.asyncio
    async def test_faithfulness_scorer_returns_parse_error_on_invalid_json(self):
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            return_value=SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="not-json"))]
            )
        )

        scorer = LLMFaithfulnessScorer(client=client)
        result = await scorer.score(_make_case())

        assert result.value == 0.0
        assert result.explanation == "Scorer parse error"

    @pytest.mark.asyncio
    async def test_answer_relevance_scorer_clamps_negative_score(self):
        client = MagicMock()
        client.chat.completions.create = AsyncMock(
            return_value=_openai_response({"score": -0.2, "explanation": "Irrelevant."})
        )

        scorer = LLMAnswerRelevanceScorer(client=client)
        result = await scorer.score(_make_case())

        assert result.metric_name == "answer_relevance"
        assert result.value == 0.0
        assert result.explanation == "Irrelevant."

    @pytest.mark.asyncio
    async def test_heuristic_context_recall_reflects_context_presence(self):
        scorer = HeuristicContextRecallScorer()

        with_context = await scorer.score(_make_case())
        without_context = await scorer.score(
            EvalCase(
                trace_id="trace-2",
                question="Q?",
                generated_answer="A",
                retrieved_context="   ",
                source_ids=["src-1"],
            )
        )

        assert with_context.value == 1.0
        assert without_context.value == 0.0


class TestGeminiScorers:
    @pytest.mark.asyncio
    async def test_gemini_faithfulness_scorer_parses_json_and_clamps(self):
        pytest.importorskip("google.genai")
        from infrastructure.evaluation.gemini_llm_scorers import GeminiFaithfulnessScorer

        client = MagicMock()
        client.aio.models.generate_content = AsyncMock(
            return_value=SimpleNamespace(text=json.dumps({"score": 1.2, "explanation": "Grounded."}))
        )

        scorer = GeminiFaithfulnessScorer(client=client, judge_model="gemini-2.5-flash")
        result = await scorer.score(_make_case())

        assert result.metric_name == "faithfulness"
        assert result.value == 1.0
        assert result.explanation == "Grounded."
        kwargs = client.aio.models.generate_content.call_args.kwargs
        assert kwargs["model"] == "gemini-2.5-flash"
        assert "What is the return policy?" in kwargs["contents"]
        assert kwargs["config"].response_mime_type == "application/json"

    @pytest.mark.asyncio
    async def test_gemini_answer_relevance_scorer_raises_on_model_failure(self):
        pytest.importorskip("google.genai")
        from infrastructure.evaluation.gemini_llm_scorers import GeminiAnswerRelevanceScorer

        client = MagicMock()
        client.aio.models.generate_content = AsyncMock(side_effect=RuntimeError("judge failed"))

        scorer = GeminiAnswerRelevanceScorer(client=client)

        with pytest.raises(RuntimeError, match="judge failed"):
            await scorer.score(_make_case())