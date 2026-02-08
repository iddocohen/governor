from __future__ import annotations

import dataclasses
import os
from typing import Any

import yaml


@dataclasses.dataclass
class Task:
    task_id: str
    title: str
    risk_level: str
    allowed_paths: list[str]
    forbidden_paths: list[str]
    required_gates: list[str]
    optional_gates: list[str]
    acceptance_criteria: list[str]
    outputs: dict[str, Any]
    max_function_lines: int | None
    body: str


class TaskParseError(RuntimeError):
    pass


def _split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    if not text.startswith("---\n"):
        raise TaskParseError("Task file must start with YAML front matter delimited by '---'.")
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        raise TaskParseError("Unable to locate closing front matter delimiter '---'.")
    front, body = parts
    metadata = yaml.safe_load(front[4:]) or {}
    return metadata, body.strip()


def load_task(path: str) -> Task:
    if not os.path.exists(path):
        raise TaskParseError(f"Task file not found: {path}")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    meta, body = _split_front_matter(text)
    required_fields = [
        "task_id",
        "title",
        "risk_level",
        "allowed_paths",
        "forbidden_paths",
        "required_gates",
        "acceptance_criteria",
        "outputs",
    ]
    missing = [k for k in required_fields if k not in meta]
    if missing:
        raise TaskParseError(f"Missing required front matter fields: {', '.join(missing)}")

    return Task(
        task_id=str(meta["task_id"]),
        title=str(meta["title"]),
        risk_level=str(meta["risk_level"]),
        allowed_paths=list(meta.get("allowed_paths") or []),
        forbidden_paths=list(meta.get("forbidden_paths") or []),
        required_gates=list(meta.get("required_gates") or []),
        optional_gates=list(meta.get("optional_gates") or []),
        acceptance_criteria=list(meta.get("acceptance_criteria") or []),
        outputs=dict(meta.get("outputs") or {}),
        max_function_lines=(
            int(meta["max_function_lines"]) if meta.get("max_function_lines") else None
        ),
        body=body,
    )
