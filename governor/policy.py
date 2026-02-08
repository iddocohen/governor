from __future__ import annotations

import dataclasses
from typing import List

from .diff import DiffResult
from .tasks import Task
from .config import Config


@dataclasses.dataclass
class PolicyResult:
    passed: bool
    reasons: List[str]

    def to_dict(self) -> dict:
        return {"passed": self.passed, "reasons": self.reasons}


def _within_allowed(path: str, allowed_prefixes: List[str]) -> bool:
    if not allowed_prefixes:
        return True
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in allowed_prefixes)


def _matches_forbidden(path: str, forbidden: List[str]) -> bool:
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in forbidden)


def evaluate_policy(task: Task, diff: DiffResult, config: Config) -> PolicyResult:
    reasons: List[str] = []

    for path in diff.changed_files:
        if not _within_allowed(path, task.allowed_paths):
            reasons.append(f"Path not allowed: {path}")
        if _matches_forbidden(path, task.forbidden_paths):
            reasons.append(f"Path forbidden: {path}")

    if len(diff.changed_files) > config.max_files_changed:
        reasons.append(
            f"Too many files changed: {len(diff.changed_files)} > {config.max_files_changed}"
        )

    if diff.total_lines > config.max_lines_changed:
        reasons.append(
            f"Too many lines changed: {diff.total_lines} > {config.max_lines_changed}"
        )

    return PolicyResult(passed=len(reasons) == 0, reasons=reasons)
