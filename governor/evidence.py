from __future__ import annotations

import json
import os
import platform
import sys
from datetime import datetime, timezone
from importlib import metadata
from typing import List, Dict, Any

from .diff import DiffResult
from .gates import GateResult
from .policy import PolicyResult
from .tasks import Task


EVIDENCE_DIR = os.path.join(".governor", "evidence")


def _env_info() -> Dict[str, Any]:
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
    os.makedirs(path, exist_ok=True)


def new_run_id() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def write_evidence(
    task: Task,
    diff: DiffResult,
    policy: PolicyResult,
    gates: List[GateResult],
    render_events: List[Dict[str, Any]],
    outputs_path: str,
    run_id: str,
) -> str:
    _ensure_dir(EVIDENCE_DIR)
    evidence = {
        "schema_version": 1,
        "run_id": run_id,
        "task": dataclass_to_dict(task),
        "diff": {
            "changed_files": diff.changed_files,
            "total_added": diff.total_added,
            "total_removed": diff.total_removed,
            "total_lines": diff.total_lines,
        },
        "policy": policy.to_dict(),
        "gates": [gate_to_dict(g) for g in gates],
        "render_events": render_events,
        "outputs_path": outputs_path,
        "environment": _env_info(),
    }
    filename = f"{task.task_id}.{run_id}.json"
    path = os.path.join(EVIDENCE_DIR, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(evidence, f, indent=2, sort_keys=True)
    return path


def gate_to_dict(g: GateResult) -> Dict[str, Any]:
    return {
        "name": g.name,
        "command": g.command,
        "exit_code": g.exit_code,
        "stdout": g.stdout,
        "stderr": g.stderr,
        "passed": g.passed,
    }


def dataclass_to_dict(task: Task) -> Dict[str, Any]:
    return {
        "task_id": task.task_id,
        "title": task.title,
        "risk_level": task.risk_level,
        "allowed_paths": task.allowed_paths,
        "forbidden_paths": task.forbidden_paths,
        "required_gates": task.required_gates,
        "acceptance_criteria": task.acceptance_criteria,
        "outputs": task.outputs,
    }
