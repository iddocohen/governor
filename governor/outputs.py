from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, Any


OUTPUTS_PATH = os.path.join(".governor", "outputs.json")


def _ensure_dir(path: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)


@dataclass
class OutputStore:
    path: str = OUTPUTS_PATH
    schema_version: int = 1
    run_id: str | None = None
    outputs: Dict[str, Dict[str, Any]] = field(default_factory=dict)

    @classmethod
    def load(cls, path: str = OUTPUTS_PATH) -> "OutputStore":
        if not os.path.exists(path):
            return cls(path=path)
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return cls(
            path=path,
            schema_version=int(data.get("schema_version", 1)),
            run_id=data.get("run_id"),
            outputs=dict(data.get("outputs", {})),
        )

    def set_run_id(self, run_id: str) -> None:
        self.run_id = run_id

    def update_task_outputs(self, task_id: str, values: Dict[str, Any]) -> None:
        if not values:
            return
        self.outputs[task_id] = values

    def save(self) -> None:
        _ensure_dir(self.path)
        payload = {
            "schema_version": self.schema_version,
            "run_id": self.run_id,
            "outputs": self.outputs,
        }
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, sort_keys=True)
