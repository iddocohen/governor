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


def _list_or_empty(value: Any) -> list[Any]:
    """Return a list for the value, or an empty list when None."""
    if value is None:
        return []
    return list(value)


def _dict_or_empty(value: Any) -> dict[str, Any]:
    """Return a dict for the value, or an empty dict when None."""
    if value is None:
        return {}
    return dict(value)


def _missing_required(field: str, merged: dict[str, Any]) -> bool:
    """Return True if a required field is missing or None."""
    if field not in merged:
        return True
    return merged[field] is None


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
        allowed_paths=_list_or_empty(meta.get("allowed_paths")),
        forbidden_paths=_list_or_empty(meta.get("forbidden_paths")),
        required_gates=_list_or_empty(meta.get("required_gates")),
        optional_gates=_list_or_empty(meta.get("optional_gates")),
        acceptance_criteria=_list_or_empty(meta.get("acceptance_criteria")),
        outputs=_dict_or_empty(meta.get("outputs")),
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
    for task_id, spec in _dict_or_empty(config.tasks).items():
        body_path = _dict_or_empty(spec).get("body_path")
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
    tasks = _dict_or_empty(config.tasks)
    if task_id not in tasks:
        raise TaskParseError(f"Task '{task_id}' not found in governor.yaml")
    spec = _dict_or_empty(tasks.get(task_id))

    risk_profile = spec.pop("risk_profile", None)
    profile_data: dict[str, Any] = {}
    if risk_profile:
        profiles = _dict_or_empty(config.risk_profiles)
        if risk_profile not in profiles:
            raise TaskParseError(f"Unknown risk_profile '{risk_profile}' for task {task_id}")
        profile_data = _dict_or_empty(profiles.get(risk_profile))

    merged: dict[str, Any] = _dict_or_empty(config.task_defaults)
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
    if body is None:
        return ""
    return str(body)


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
    missing = [k for k in required_fields if _missing_required(k, merged)]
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
        allowed_paths=_list_or_empty(merged.get("allowed_paths")),
        forbidden_paths=_list_or_empty(merged.get("forbidden_paths")),
        required_gates=_list_or_empty(merged.get("required_gates")),
        optional_gates=_list_or_empty(merged.get("optional_gates")),
        acceptance_criteria=_list_or_empty(merged.get("acceptance_criteria")),
        outputs=_dict_or_empty(merged.get("outputs")),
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

    tasks = _dict_or_empty(config.tasks)
    if task_path in tasks:
        return load_task_from_registry(task_path, config, repo_root=repo_root)

    raise TaskParseError(f"Task file not found: {task_path}")
