from __future__ import annotations

import dataclasses
import os
from pathlib import Path
from typing import Any

import yaml

from .config import Config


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
    max_files_changed: int | None
    max_lines_changed: int | None
    max_lines_added: int | None
    max_lines_removed: int | None
    body: str


class TaskParseError(RuntimeError):
    pass


def _split_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """Split YAML front matter from task body text."""
    if not text.startswith("---\n"):
        raise TaskParseError("Task file must start with YAML front matter delimited by '---'.")
    parts = text.split("\n---\n", 1)
    if len(parts) != 2:
        raise TaskParseError("Unable to locate closing front matter delimiter '---'.")
    front, body = parts
    metadata = yaml.safe_load(front[4:]) or {}
    return metadata, body.strip()


def load_task(path: str) -> Task:
    """Load a task file with YAML front matter."""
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
        max_files_changed=(
            int(meta["max_files_changed"]) if meta.get("max_files_changed") is not None else None
        ),
        max_lines_changed=(
            int(meta["max_lines_changed"]) if meta.get("max_lines_changed") is not None else None
        ),
        max_lines_added=(
            int(meta["max_lines_added"]) if meta.get("max_lines_added") is not None else None
        ),
        max_lines_removed=(
            int(meta["max_lines_removed"]) if meta.get("max_lines_removed") is not None else None
        ),
        body=body,
    )


def load_task_body(path: str) -> str:
    """Load task body text from a Markdown file (no front matter)."""
    if not os.path.exists(path):
        raise TaskParseError(f"Task body file not found: {path}")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if text.startswith("---\n"):
        raise TaskParseError(
            "Task body files must not include front matter; move metadata to governor.yaml"
        )
    return text.strip()


def _resolve_body_path(body_path: str, repo_root: str) -> Path:
    """Resolve a task body path within the repo root."""
    base = Path(repo_root).resolve()
    resolved = (base / body_path).resolve()
    if not str(resolved).startswith(str(base)):
        raise TaskParseError("Task body path escapes repository root")
    if not resolved.exists():
        raise TaskParseError(f"Task body file not found: {resolved}")
    return resolved


def resolve_task_id(task_path: str, config: Config, repo_root: str = ".") -> str:
    """Resolve a task id from a task path using the task registry."""
    target = Path(repo_root, task_path).resolve()
    for task_id, spec in (config.tasks or {}).items():
        body_path = (spec or {}).get("body_path")
        if not body_path:
            continue
        try:
            candidate = _resolve_body_path(body_path, repo_root)
        except TaskParseError:
            continue
        if candidate == target:
            return str(task_id)
    return Path(task_path).stem


def _merge_task_metadata(task_id: str, config: Config) -> dict[str, Any]:
    """Merge task defaults, risk profile, and task spec."""
    tasks = config.tasks or {}
    if task_id not in tasks:
        raise TaskParseError(f"Task '{task_id}' not found in governor.yaml")
    spec = dict(tasks.get(task_id) or {})

    risk_profile = spec.pop("risk_profile", None)
    profile_data = {}
    if risk_profile:
        profiles = config.risk_profiles or {}
        if risk_profile not in profiles:
            raise TaskParseError(f"Unknown risk_profile '{risk_profile}' for task {task_id}")
        profile_data = dict(profiles.get(risk_profile) or {})

    merged: dict[str, Any] = {}
    merged.update(config.task_defaults or {})
    merged.update(profile_data)
    merged.update(spec)
    merged.setdefault("task_id", task_id)
    return merged


def _resolve_task_body(task_id: str, merged: dict[str, Any], repo_root: str) -> str:
    """Resolve task body from inline text or body_path."""
    body = merged.pop("body", None)
    body_path = merged.pop("body_path", None)
    if body is not None and body_path is not None:
        raise TaskParseError(f"Task {task_id} cannot define both body and body_path")
    if body_path:
        body = load_task_body(str(_resolve_body_path(body_path, repo_root)))
    return body or ""


def _validate_task_fields(task_id: str, merged: dict[str, Any]) -> None:
    """Validate required task fields are present."""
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
    missing = [k for k in required_fields if k not in merged or merged[k] is None]
    if missing:
        raise TaskParseError(
            f"Task '{task_id}' missing required fields in governor.yaml: {', '.join(missing)}"
        )


def load_task_from_registry(task_id: str, config: Config, repo_root: str = ".") -> Task:
    """Build a Task from the governor.yaml registry."""
    merged = _merge_task_metadata(task_id, config)
    body = _resolve_task_body(task_id, merged, repo_root)
    _validate_task_fields(task_id, merged)
    return Task(
        task_id=str(merged["task_id"]),
        title=str(merged["title"]),
        risk_level=str(merged["risk_level"]),
        allowed_paths=list(merged.get("allowed_paths") or []),
        forbidden_paths=list(merged.get("forbidden_paths") or []),
        required_gates=list(merged.get("required_gates") or []),
        optional_gates=list(merged.get("optional_gates") or []),
        acceptance_criteria=list(merged.get("acceptance_criteria") or []),
        outputs=dict(merged.get("outputs") or {}),
        max_function_lines=(
            int(merged["max_function_lines"]) if merged.get("max_function_lines") else None
        ),
        max_files_changed=(
            int(merged["max_files_changed"])
            if merged.get("max_files_changed") is not None
            else None
        ),
        max_lines_changed=(
            int(merged["max_lines_changed"])
            if merged.get("max_lines_changed") is not None
            else None
        ),
        max_lines_added=(
            int(merged["max_lines_added"]) if merged.get("max_lines_added") is not None else None
        ),
        max_lines_removed=(
            int(merged["max_lines_removed"])
            if merged.get("max_lines_removed") is not None
            else None
        ),
        body=body,
    )


def load_task_for_path(task_path: str, config: Config, repo_root: str = ".") -> Task:
    """Load a task from a file path or registry mapping."""
    path = Path(repo_root, task_path).resolve()
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if text.startswith("---\n"):
            return load_task(str(path))
        task_id = resolve_task_id(task_path, config, repo_root=repo_root)
        try:
            return load_task_from_registry(task_id, config, repo_root=repo_root)
        except TaskParseError as exc:
            raise TaskParseError(
                f"Task file {task_path} has no front matter and is not registered in governor.yaml"
            ) from exc

    if task_path in (config.tasks or {}):
        return load_task_from_registry(task_path, config, repo_root=repo_root)

    raise TaskParseError(f"Task file not found: {task_path}")
