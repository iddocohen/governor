from __future__ import annotations

import dataclasses
import os
from typing import Any

import yaml


@dataclasses.dataclass
class Config:
    schema_version: int = 1
    max_files_changed: int = 25
    max_lines_changed: int = 800
    max_function_lines: int | None = None
    gates: dict[str, str] = dataclasses.field(
        default_factory=lambda: {
            "format": "black --check .",
            "lint": "ruff .",
            "tests": "pytest",
        }
    )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        return cls(
            schema_version=int(data.get("schema_version", 1)),
            max_files_changed=int(data.get("max_files_changed", 25)),
            max_lines_changed=int(data.get("max_lines_changed", 800)),
            max_function_lines=(
                int(data["max_function_lines"]) if data.get("max_function_lines") else None
            ),
            gates=dict(data.get("gates", {})) or cls().gates,
        )


def load_config(path: str | None = None) -> Config:
    """Load config from YAML file if present, else return defaults."""
    if path is None:
        path = "governor.yaml"
    if not os.path.exists(path):
        return Config()
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    return Config.from_dict(data)
