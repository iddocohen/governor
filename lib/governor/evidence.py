from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from .tasks import Task

EVIDENCE_DIR = os.path.join(".governor", "evidence")


@dataclass(frozen=True)
class GateResult:
    name: str
    kind: str
    cmd: str
    status: str
    duration_ms: int
    stdout_tail: str
    stderr_tail: str


@dataclass(frozen=True)
class EvidenceInputs:
    task: Task
    profile: str
    base_sha: str
    head_sha: str
    scope_include: list[str]
    scope_exclude: list[str]
    policies: dict[str, Any]
    required_gates: list[str]
    gate_results: list[GateResult]


def new_run_id() -> str:
    return str(uuid.uuid4())


def _timestamp() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def _ensure_dir(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def _tail(text: str, limit: int = 1000) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[-limit:]


def write_evidence(inputs: EvidenceInputs, decision: str, run_id: str | None = None) -> str:
    """Write evidence bundle with schema v2."""
    evidence_dir = EVIDENCE_DIR
    _ensure_dir(evidence_dir)
    run_id = run_id or new_run_id()

    evidence = {
        "schema_version": 2,
        "run_id": run_id,
        "timestamp_utc": _timestamp(),
        "task": {
            "id": inputs.task.task_id,
            "title": inputs.task.title,
            "intent": inputs.task.intent,
            "acceptance_criteria": inputs.task.acceptance_criteria,
        },
        "profile": inputs.profile,
        "repo": {
            "base_sha": inputs.base_sha,
            "head_sha": inputs.head_sha,
        },
        "scope": {
            "include": inputs.scope_include,
            "exclude": inputs.scope_exclude,
        },
        "policies": inputs.policies,
        "gates": {
            "required": inputs.required_gates,
            "results": [
                {
                    "name": result.name,
                    "kind": result.kind,
                    "cmd": result.cmd,
                    "status": result.status,
                    "duration_ms": result.duration_ms,
                    "stdout_tail": result.stdout_tail,
                    "stderr_tail": result.stderr_tail,
                }
                for result in inputs.gate_results
            ],
        },
        "decision": decision,
    }
    filename = f"{inputs.task.task_id}.{run_id}.json"
    path = os.path.join(evidence_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(evidence, f, indent=2, sort_keys=True)
    return path
