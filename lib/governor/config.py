from __future__ import annotations

import dataclasses
import os
from typing import Any

import yaml


def _parse_value(
    data: dict[str, Any],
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


@dataclasses.dataclass
class Config:
    """Runtime configuration for Governor policies and gates."""

    schema_version: int = 1
    max_files_changed: int = 25
    max_lines_changed: int = 800
    max_lines_added: int | None = None
    max_lines_removed: int | None = None
    max_function_lines: int | None = None
    docstring_required: bool = False
    docstring_severity: str = "fail"
    min_comment_ratio: float | None = None
    comment_ratio_severity: str = "fail"
    detect_unused_functions: bool = False
    unused_function_severity: str = "fail"
    detect_unused_files: bool = False
    unused_file_severity: str = "fail"
    detect_duplicate_files: bool = False
    duplicate_file_severity: str = "fail"
    detect_duplicate_functions: bool = False
    duplicate_function_severity: str = "fail"
    detect_duplicate_folders: bool = False
    duplicate_folder_severity: str = "fail"
    simplicity: dict[str, Any] = dataclasses.field(default_factory=dict)
    evidence_retention: dict[str, Any] = dataclasses.field(default_factory=dict)
    public_api: dict[str, Any] = dataclasses.field(default_factory=dict)
    slop_diff_heuristics: dict[str, Any] = dataclasses.field(default_factory=dict)
    gates: dict[str, str] = dataclasses.field(
        default_factory=lambda: {
            "format": "black --check .",
            "lint": "ruff .",
            "tests": "pytest",
        }
    )
    task_defaults: dict[str, Any] = dataclasses.field(default_factory=dict)
    risk_profiles: dict[str, dict[str, Any]] = dataclasses.field(default_factory=dict)
    tasks: dict[str, dict[str, Any]] = dataclasses.field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Config:
        """Construct Config from dict, supporting value/severity dicts."""
        doc_required, doc_sev = _parse_value(data, "docstring_required", False, "fail")
        comment_ratio, comment_sev = _parse_value(data, "min_comment_ratio", None, "fail")
        unused_fn, unused_fn_sev = _parse_value(data, "detect_unused_functions", False, "fail")
        unused_file, unused_file_sev = _parse_value(data, "detect_unused_files", False, "fail")
        dup_files, dup_files_sev = _parse_value(data, "detect_duplicate_files", False, "fail")
        dup_funcs, dup_funcs_sev = _parse_value(data, "detect_duplicate_functions", False, "fail")
        dup_folders, dup_folders_sev = _parse_value(data, "detect_duplicate_folders", False, "fail")

        return cls(
            schema_version=int(data.get("schema_version", 1)),
            max_files_changed=int(data.get("max_files_changed", 25)),
            max_lines_changed=int(data.get("max_lines_changed", 800)),
            max_lines_added=(
                int(data["max_lines_added"]) if data.get("max_lines_added") is not None else None
            ),
            max_lines_removed=(
                int(data["max_lines_removed"])
                if data.get("max_lines_removed") is not None
                else None
            ),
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
            detect_duplicate_files=bool(dup_files),
            duplicate_file_severity=dup_files_sev,
            detect_duplicate_functions=bool(dup_funcs),
            duplicate_function_severity=dup_funcs_sev,
            detect_duplicate_folders=bool(dup_folders),
            duplicate_folder_severity=dup_folders_sev,
            gates=dict(data.get("gates", {})) or cls().gates,
            simplicity=dict(data.get("simplicity", {})),
            evidence_retention=dict(data.get("evidence_retention", {})),
            public_api=dict(data.get("public_api", {})),
            slop_diff_heuristics=dict(data.get("slop_diff_heuristics", {})),
            task_defaults=dict(data.get("task_defaults", {})),
            risk_profiles=dict(data.get("risk_profiles", {})),
            tasks=dict(data.get("tasks", {})),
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
