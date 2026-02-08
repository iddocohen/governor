from __future__ import annotations

import ast
import dataclasses
import os

from .config import Config
from .diff import DiffResult
from .tasks import Task


@dataclasses.dataclass
class PolicyResult:
    passed: bool
    reasons: list[str]

    def to_dict(self) -> dict:
        return {"passed": self.passed, "reasons": self.reasons}


def _within_allowed(path: str, allowed_prefixes: list[str]) -> bool:
    if not allowed_prefixes:
        return True
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in allowed_prefixes)


def _matches_forbidden(path: str, forbidden: list[str]) -> bool:
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in forbidden)


def evaluate_policy(
    task: Task, diff: DiffResult, config: Config, repo_root: str = "."
) -> PolicyResult:
    reasons: list[str] = []
    effective_max_fn = (
        task.max_function_lines
        if task.max_function_lines is not None
        else config.max_function_lines
    )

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
        reasons.append(f"Too many lines changed: {diff.total_lines} > {config.max_lines_changed}")

    if effective_max_fn is not None:
        reasons.extend(_check_function_lengths(diff, effective_max_fn, repo_root))

    return PolicyResult(passed=len(reasons) == 0, reasons=reasons)


def _check_function_lengths(diff: DiffResult, max_lines: int, repo_root: str) -> list[str]:
    reasons: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py"):
            continue
        try:
            with open(os.path.join(repo_root, path), encoding="utf-8") as f:
                source = f.read()
        except FileNotFoundError:
            continue
        try:
            tree = ast.parse(source, filename=path)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if not hasattr(node, "end_lineno") or node.end_lineno is None:
                    continue
                length = node.end_lineno - node.lineno + 1
                if length <= max_lines:
                    continue
                func_name = getattr(node, "name", "<anonymous>")
                reasons.append(
                    "Function too long "
                    f"({length} > {max_lines}): {path}::{func_name} "
                    f"lines {node.lineno}-{node.end_lineno}"
                )
    return reasons
