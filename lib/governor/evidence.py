from __future__ import annotations

import dataclasses
import json
import os
import uuid
from datetime import UTC, datetime
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticsSummary, RiskSignals
from governor.tasks import Task


@dataclasses.dataclass(frozen=True)
class GateResult:
    """Result for a single gate execution."""

    name: str
    kind: str
    cmd: str
    status: str
    duration_ms: int
    stdout_tail: str
    stderr_tail: str


@dataclasses.dataclass(frozen=True)
class EvidenceInputs:
    """Inputs required to build an evidence bundle."""

    task: Task
    intent_id: str
    profile_name: str
    base_sha: str
    head_sha: str
    env: dict[str, Any]
    diff_summary: dict[str, Any]
    gates: list[GateResult]
    diagnostics: list[Diagnostic]
    diagnostics_summary: DiagnosticsSummary
    templates: list[dict[str, Any]]
    risk_signals: RiskSignals
    refactor_like: bool
    artifacts: dict[str, str]


def _now_utc() -> str:
    return datetime.now(UTC).isoformat()


def _diagnostic_payload(diag: Diagnostic) -> dict[str, Any]:
    return {
        "code": diag.code,
        "severity": diag.severity,
        "category": diag.category,
        "message": diag.message,
        "fix": diag.fix,
        "location": {
            "path": diag.location.path,
            "line": diag.location.line,
            "column": diag.location.column,
        }
        if diag.location
        else None,
        "evidence": diag.evidence,
    }


def write_evidence(inputs: EvidenceInputs, evidence_dir: str) -> str:
    """Write evidence bundle and return its path."""
    run_id = str(uuid.uuid4())
    os.makedirs(evidence_dir, exist_ok=True)
    path = os.path.join(evidence_dir, f"{inputs.task.task_id}.{run_id}.json")

    by_category: dict[str, int] = {}
    for diag in inputs.diagnostics:
        by_category[diag.category] = by_category.get(diag.category, 0) + 1

    payload = {
        "schema_version": 3,
        "run_id": run_id,
        "timestamp_utc": _now_utc(),
        "task": {
            "id": inputs.task.task_id,
            "title": inputs.task.title,
            "intent": inputs.intent_id,
            "acceptance_criteria": inputs.task.acceptance_criteria,
        },
        "profile": inputs.profile_name,
        "repo": {
            "base_sha": inputs.base_sha,
            "head_sha": inputs.head_sha,
        },
        "environment": inputs.env,
        "diff": inputs.diff_summary,
        "gates": {
            "results": [dataclasses.asdict(result) for result in inputs.gates],
        },
        "diagnostics": {
            "summary": dataclasses.asdict(inputs.diagnostics_summary),
            "by_category": by_category,
            "items": [_diagnostic_payload(diag) for diag in inputs.diagnostics],
        },
        "templates": inputs.templates,
        "risk_signals": dataclasses.asdict(inputs.risk_signals),
        "refactor_like": inputs.refactor_like,
        "artifacts": inputs.artifacts,
    }

    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    return path
