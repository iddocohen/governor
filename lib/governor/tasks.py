from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import yaml


class TaskParseError(RuntimeError):
    """Raised when a task file is invalid."""


@dataclasses.dataclass(frozen=True)
class Task:
    """Task definition loaded from tasks/*.md."""

    version: int
    task_id: str
    title: str
    intent: str
    acceptance_criteria: list[str]
    body: str
    diagnostics_profile: str | None = None
    diagnostics_enforce: bool = False


def _split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Split YAML front matter from task body."""
    if not text.startswith("---\n"):
        raise TaskParseError("Task file must start with YAML front matter delimited by '---'.")
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        raise TaskParseError("Unable to locate closing front matter delimiter '---'.")
    front, body = parts
    metadata = yaml.safe_load(front[4:]) or {}
    if not isinstance(metadata, dict):
        raise TaskParseError("Task front matter must be a mapping")
    return metadata, body.strip()


def load_task(path: str) -> Task:
    """Load a task file with YAML front matter."""
    task_path = Path(path)
    if not task_path.exists():
        raise TaskParseError(f"Task file not found: {task_path}")
    text = task_path.read_text(encoding="utf-8")
    meta, body = _split_front_matter(text)
    required = {"version", "id", "title", "intent", "acceptance_criteria"}
    optional = {"diagnostics_profile", "diagnostics_enforce"}
    missing = [key for key in required if key not in meta]
    if missing:
        raise TaskParseError(f"Task missing required fields: {', '.join(missing)}")
    extra = [key for key in meta.keys() if key not in required | optional]
    if extra:
        raise TaskParseError(f"Task front matter has unsupported fields: {', '.join(extra)}")

    version = int(meta["version"])
    if version != 1:
        raise TaskParseError(f"Unsupported task version: {version}")
    acceptance = list(meta.get("acceptance_criteria") or [])
    return Task(
        version=version,
        task_id=str(meta["id"]),
        title=str(meta["title"]),
        intent=str(meta["intent"]),
        acceptance_criteria=[str(item) for item in acceptance],
        body=body,
        diagnostics_profile=(
            str(meta["diagnostics_profile"])
            if meta.get("diagnostics_profile") is not None
            else None
        ),
        diagnostics_enforce=bool(meta.get("diagnostics_enforce", False)),
    )
