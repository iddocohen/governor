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
    docstring_required: bool = False
    docstring_severity: str = "warn"
    min_comment_ratio: float | None = None
    comment_ratio_severity: str = "warn"
    detect_unused_functions: bool = False
    unused_function_severity: str = "warn"
    detect_unused_files: bool = False
    unused_file_severity: str = "warn"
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
            docstring_required=bool(data.get("docstring_required", False)),
            docstring_severity=str(data.get("docstring_severity", "warn")),
            min_comment_ratio=(
                float(data["min_comment_ratio"]) if data.get("min_comment_ratio") else None
            ),
            comment_ratio_severity=str(data.get("comment_ratio_severity", "warn")),
            detect_unused_functions=bool(data.get("detect_unused_functions", False)),
            unused_function_severity=str(data.get("unused_function_severity", "warn")),
            detect_unused_files=bool(data.get("detect_unused_files", False)),
            unused_file_severity=str(data.get("unused_file_severity", "warn")),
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
