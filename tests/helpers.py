from __future__ import annotations

from dataclasses import replace
from pathlib import Path
import tempfile
from typing import Any, Mapping

from hegelplayer.config import AppConfig, ModelConfig
from hegelplayer.model import ModelCompletion
from hegelplayer.store import RunStore


def config(**kwargs: Any) -> AppConfig:
    base = AppConfig(model=ModelConfig(model_id="test-model", managed=False))
    return replace(base, **kwargs)


def make_store(root: Path, run_id: str = "test-run") -> RunStore:
    return RunStore.create(
        root,
        run_id,
        {
            "schema_version": 1,
            "run_id": run_id,
            "status": "created",
            "started_at_utc": "2026-08-23T00:00:00.000Z",
            "ended_at_utc": None,
        },
    )


class QueueClient:
    def __init__(self, responses: list[Mapping[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def complete_structured(self, **kwargs: Any) -> ModelCompletion:
        self.calls.append(kwargs)
        response = self.responses.pop(0)
        import json
        return ModelCompletion(response, json.dumps(response), "stop", 10, 5, 15, 0.01)

