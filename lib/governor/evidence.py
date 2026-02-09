from __future__ import annotations

import dataclasses
import json
import os
import platform
import sys
from datetime import UTC, datetime
from importlib import metadata
from typing import Any

from .diff import DiffResult
from .gates import GateResult
from .policy import PolicyResult
from .tasks import Task

EVIDENCE_DIR = os.path.join(".governor", "evidence")


@dataclasses.dataclass
class EvidenceInputs:
    """Inputs for evidence bundle generation."""

    task: Task
    diff: DiffResult
    policy: PolicyResult
    gates: list[GateResult]
    render_events: list[dict[str, Any]]
    outputs_path: str
    run_id: str


def _env_info() -> dict[str, Any]:
    """Collect environment metadata for evidence bundles."""
    packages = {}
    for pkg in ["black", "ruff", "pytest", "PyYAML"]:
        try:
            packages[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            packages[pkg] = None
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "packages": packages,
    }


def _ensure_dir(path: str) -> None:
    """Ensure a directory exists."""
    os.makedirs(path, exist_ok=True)


def _parse_positive_int(value: Any) -> int | None:
    """Parse a positive integer or return None."""
    if value is None or isinstance(value, bool):
        return None
    parsed: int | None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = None
    if parsed is None or parsed < 1:
        return None
    return parsed


def _parse_retention(retention: dict[str, Any] | None) -> tuple[bool, int | None, int | None]:
    """Normalize retention settings."""
    if not retention:
        return False, None, None
    enabled = bool(retention.get("enabled", False))
    max_total = _parse_positive_int(retention.get("max_total"))
    max_per_task = _parse_positive_int(retention.get("max_per_task"))
    return enabled, max_total, max_per_task


def _evidence_entries(evidence_dir: str) -> list[tuple[str, str, str]]:
    """List evidence files as (path, task_id, run_id)."""
    if not os.path.isdir(evidence_dir):
        return []
    entries: list[tuple[str, str, str]] = []
    for name in os.listdir(evidence_dir):
        if not name.endswith(".json"):
            continue
        parts = name.rsplit(".", 2)
        if len(parts) != 3 or parts[2] != "json":
            continue
        task_id, run_id, _ = parts
        entries.append((os.path.join(evidence_dir, name), task_id, run_id))
    return entries


def _sort_entries(entries: list[tuple[str, str, str]]) -> list[tuple[str, str, str]]:
    """Sort evidence entries by run_id then path."""
    return sorted(entries, key=lambda item: (item[2], item[0]))


def _apply_per_task_limit(
    entries: list[tuple[str, str, str]],
    max_per_task: int | None,
) -> tuple[list[tuple[str, str, str]], list[str]]:
    """Apply per-task retention limits."""
    if max_per_task is None:
        return entries, []
    grouped: dict[str, list[tuple[str, str, str]]] = {}
    for entry in entries:
        grouped.setdefault(entry[1], []).append(entry)
    retained: list[tuple[str, str, str]] = []
    to_delete: list[str] = []
    for task_entries in grouped.values():
        task_entries = _sort_entries(task_entries)
        if len(task_entries) > max_per_task:
            for entry in task_entries[:-max_per_task]:
                to_delete.append(entry[0])
            retained.extend(task_entries[-max_per_task:])
        else:
            retained.extend(task_entries)
    return _sort_entries(retained), to_delete


def _apply_total_limit(
    entries: list[tuple[str, str, str]],
    max_total: int | None,
) -> list[str]:
    """Return paths to delete based on total retention limits."""
    if max_total is None:
        return []
    if len(entries) <= max_total:
        return []
    return [entry[0] for entry in entries[:-max_total]]


def _delete_paths(paths: list[str], keep_paths: set[str]) -> None:
    """Delete paths on disk, skipping keep_paths."""
    for path in sorted(set(paths)):
        if path in keep_paths:
            continue
        try:
            os.remove(path)
        except FileNotFoundError:
            continue


def _apply_retention(
    evidence_dir: str,
    retention: dict[str, Any] | None,
    keep_paths: set[str] | None = None,
) -> None:
    """Remove old evidence files based on retention settings."""
    enabled, max_total, max_per_task = _parse_retention(retention)
    if not enabled:
        return
    keep_paths = keep_paths or set()
    entries = _evidence_entries(evidence_dir)
    if not entries:
        return
    entries = _sort_entries(entries)
    entries, to_delete = _apply_per_task_limit(entries, max_per_task)
    to_delete.extend(_apply_total_limit(entries, max_total))
    _delete_paths(to_delete, keep_paths)


def new_run_id() -> str:
    """Return a UTC run identifier."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def write_evidence(
    inputs: EvidenceInputs,
    retention: dict[str, Any] | None = None,
    evidence_dir: str | None = None,
) -> str:
    """Write an evidence bundle and apply retention rules."""
    evidence_dir = evidence_dir or EVIDENCE_DIR
    _ensure_dir(evidence_dir)
    evidence = {
        "schema_version": 1,
        "run_id": inputs.run_id,
        "task": dataclass_to_dict(inputs.task),
        "diff": {
            "changed_files": inputs.diff.changed_files,
            "total_added": inputs.diff.total_added,
            "total_removed": inputs.diff.total_removed,
            "total_lines": inputs.diff.total_lines,
        },
        "policy": inputs.policy.to_dict(),
        "gates": [gate_to_dict(g) for g in inputs.gates],
        "render_events": inputs.render_events,
        "outputs_path": inputs.outputs_path,
        "environment": _env_info(),
    }
    filename = f"{inputs.task.task_id}.{inputs.run_id}.json"
    path = os.path.join(evidence_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(evidence, f, indent=2, sort_keys=True)
    _apply_retention(evidence_dir, retention, keep_paths={path})
    return path


def gate_to_dict(g: GateResult) -> dict[str, Any]:
    """Serialize a gate result."""
    return {
        "name": g.name,
        "command": g.command,
        "exit_code": g.exit_code,
        "stdout": g.stdout,
        "stderr": g.stderr,
        "passed": g.passed,
        "optional": g.optional,
    }


def dataclass_to_dict(task: Task) -> dict[str, Any]:
    """Serialize task metadata for evidence output."""
    return {
        "task_id": task.task_id,
        "title": task.title,
        "risk_level": task.risk_level,
        "allowed_paths": task.allowed_paths,
        "forbidden_paths": task.forbidden_paths,
        "required_gates": task.required_gates,
        "acceptance_criteria": task.acceptance_criteria,
        "outputs": task.outputs,
        "max_function_lines": task.max_function_lines,
        "max_files_changed": task.max_files_changed,
        "max_lines_changed": task.max_lines_changed,
        "max_lines_added": task.max_lines_added,
        "max_lines_removed": task.max_lines_removed,
    }
