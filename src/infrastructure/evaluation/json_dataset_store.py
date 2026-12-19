"""
JsonFileDatasetStore — implements DatasetStorePort using local JSON files.

Used for:
- Development and CI (golden datasets checked into the repo under tests/eval/datasets/).
- Offline batch eval runs without a database dependency.

In production, swap with a PostgresDatasetStore or MLflowDatasetStore
through the same DatasetStorePort interface.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from evaluation.domain.eval_case import EvalCase, EvalDataset

logger = logging.getLogger(__name__)


class JsonFileDatasetStore:
    """
    Loads EvalDataset objects from JSON files on disk.

    File layout (one file per dataset):
    {
        "id": "golden-v1",
        "name": "Golden Q&A v1",
        "version": "1.0.0",
        "description": "Hand-curated question/answer pairs",
        "cases": [
            {
                "trace_id": "manual-001",
                "question": "What is X?",
                "generated_answer": "",         <- empty for offline golden datasets
                "retrieved_context": "...",
                "reference_answer": "X is ...",
                "source_ids": ["doc-1"]
            },
            ...
        ]
    }
    """

    def __init__(self, datasets_dir: Path) -> None:
        self._dir = datasets_dir
        self._dir.mkdir(parents=True, exist_ok=True)

    async def load(self, dataset_id: str) -> EvalDataset | None:
        path = self._dir / f"{dataset_id}.json"
        if not path.exists():
            logger.warning("Dataset not found: %s", path)
            return None

        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as e:
            logger.error("Failed to load dataset %s: %s", dataset_id, e)
            return None

        cases = [
            EvalCase(
                trace_id=c.get("trace_id", ""),
                question=c["question"],
                generated_answer=c.get("generated_answer", ""),
                retrieved_context=c.get("retrieved_context", ""),
                reference_answer=c.get("reference_answer"),
                source_ids=c.get("source_ids", []),
                metadata=c.get("metadata", {}),
            )
            for c in data.get("cases", [])
        ]

        return EvalDataset(
            id=data.get("id", dataset_id),
            name=data.get("name", dataset_id),
            version=data.get("version", "1.0.0"),
            description=data.get("description", ""),
            cases=cases,
        )

    async def save(self, dataset: EvalDataset) -> None:
        path = self._dir / f"{dataset.id}.json"
        payload = {
            "id": dataset.id,
            "name": dataset.name,
            "version": dataset.version,
            "description": dataset.description,
            "created_at": dataset.created_at.isoformat(),
            "cases": [
                {
                    "trace_id": c.trace_id,
                    "question": c.question,
                    "generated_answer": c.generated_answer,
                    "retrieved_context": c.retrieved_context,
                    "reference_answer": c.reference_answer,
                    "source_ids": c.source_ids,
                    "metadata": c.metadata,
                }
                for c in dataset.cases
            ],
        }
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.info("Dataset saved: %s (%d cases)", path, len(dataset.cases))

    async def list_datasets(self) -> list[dict]:
        result = []
        for p in sorted(self._dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                result.append({
                    "id": data.get("id", p.stem),
                    "name": data.get("name", p.stem),
                    "version": data.get("version", "?"),
                    "case_count": len(data.get("cases", [])),
                })
            except Exception:
                continue
        return result
