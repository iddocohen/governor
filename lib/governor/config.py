from __future__ import annotations

import dataclasses
import os
from typing import Any

import yaml


@dataclasses.dataclass
class Config:
    """Runtime configuration for Governor policies and gates."""

    schema_version: int = 1
    max_files_changed: int = 25
    max_lines_changed: int = 800
    max_function_lines: int | None = None
    docstring_required: bool = False
    docstring_severity: str = "fail"
    min_comment_ratio: float | None = None
    comment_ratio_severity: str = "fail"
    detect_unused_functions: bool = False
    unused_function_severity: str = "fail"
    detect_unused_files: bool = False
    unused_file_severity: str = "fail"
    gates: dict[str, str] = dataclasses.field(
        default_factory=lambda: {
            "format": "black --check .",
            "lint": "ruff .",
            "tests": "pytest",
        }
    )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        """Construct Config from dict, supporting value/severity dicts."""

        def _parse_value(
            key: str,
            default_value: Any,
            default_severity: str = "fail",
        ) -> tuple[Any, str]:
            """Extract value and severity from scalar or mapping."""
            val = data.get(key, default_value)
            if isinstance(val, dict):
                value = val.get("value", default_value)
                severity = str(val.get("severity", default_severity))
            else:
                value = val
                severity = default_severity
            return value, severity

        doc_required, doc_sev = _parse_value("docstring_required", False, "fail")
        comment_ratio, comment_sev = _parse_value("min_comment_ratio", None, "fail")
        unused_fn, unused_fn_sev = _parse_value("detect_unused_functions", False, "fail")
        unused_file, unused_file_sev = _parse_value("detect_unused_files", False, "fail")

        return cls(
            schema_version=int(data.get("schema_version", 1)),
            max_files_changed=int(data.get("max_files_changed", 25)),
            max_lines_changed=int(data.get("max_lines_changed", 800)),
            max_function_lines=(
                int(data["max_function_lines"]) if data.get("max_function_lines") else None
            ),
            docstring_required=bool(doc_required),
            docstring_severity=doc_sev,
            min_comment_ratio=float(comment_ratio) if comment_ratio not in (None, "") else None,
            comment_ratio_severity=comment_sev,
            detect_unused_functions=bool(unused_fn),
            unused_function_severity=unused_fn_sev,
            detect_unused_files=bool(unused_file),
            unused_file_severity=unused_file_sev,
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
