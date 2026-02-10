from __future__ import annotations

import importlib
import subprocess
import time
from typing import Any

from governor.evidence import GateResult
from governor.intent import IntentConfig


class GateError(RuntimeError):
    """Raised when gate execution fails unexpectedly."""


def _tail(text: str, limit: int = 1000) -> str:
    if len(text) <= limit:
        return text
    return text[-limit:]


def _import_callable(spec: str):
    module_name, _, func_name = spec.partition(":")
    if not module_name or not func_name:
        raise GateError(f"Invalid python gate spec: {spec}")
    module = importlib.import_module(module_name)
    func = getattr(module, func_name, None)
    if not callable(func):
        raise GateError(f"Gate callable not found: {spec}")
    return func


def run_diff_budgets(*, diff, intent: IntentConfig, **_kwargs: Any) -> tuple[bool, str]:
    """Enforce diff budget limits from intent configuration."""
    budgets = intent.diff_budgets
    max_files = budgets.get("max_files_changed")
    max_lines = budgets.get("max_lines_changed")
    max_added = budgets.get("max_lines_added")
    max_removed = budgets.get("max_lines_removed")
    issues: list[str] = []
    if max_files is not None and len(diff.changed_files) > int(max_files):
        issues.append(f"files changed {len(diff.changed_files)} > {max_files}")
    if max_lines is not None and diff.total_lines > int(max_lines):
        issues.append(f"lines changed {diff.total_lines} > {max_lines}")
    if max_added is not None and diff.total_added > int(max_added):
        issues.append(f"lines added {diff.total_added} > {max_added}")
    if max_removed is not None and diff.total_removed > int(max_removed):
        issues.append(f"lines removed {diff.total_removed} > {max_removed}")
    if intent.allowed_paths or intent.forbidden_paths:
        from governor.scope import path_allowed

        for path in diff.changed_files:
            if not path_allowed(path, intent.allowed_paths, intent.forbidden_paths):
                issues.append(f"path not allowed by intent: {path}")
    if issues:
        return False, "Diff budgets exceeded: " + "; ".join(issues)
    return True, ""


def run_gates(
    gate_names: list[str],
    gates: dict[str, Any],
    repo_root: str,
    env: dict[str, str],
    diff,
    intent: IntentConfig,
    config,
) -> list[GateResult]:
    """Run gates in order and return results."""
    results: list[GateResult] = []
    for name in gate_names:
        if name not in gates:
            raise GateError(f"Gate '{name}' not defined")
        spec = gates[name]
        start = time.perf_counter()
        stdout = ""
        stderr = ""
        status = "pass"
        if spec.kind == "shell":
            proc = subprocess.run(
                spec.cmd,
                shell=True,
                cwd=repo_root,
                capture_output=True,
                text=True,
                env=env,
                check=False,
            )
            stdout = proc.stdout
            stderr = proc.stderr
            if proc.returncode != 0:
                status = "fail"
        elif spec.kind == "python":
            try:
                func = _import_callable(spec.cmd)
                ok, message = func(
                    repo_root=repo_root,
                    diff=diff,
                    intent=intent,
                    config=config,
                )
                stdout = message or ""
                status = "pass" if ok else "fail"
            except Exception as exc:
                stderr = str(exc)
                status = "fail"
        else:
            raise GateError(f"Unknown gate kind: {spec.kind}")
        duration_ms = int((time.perf_counter() - start) * 1000)
        results.append(
            GateResult(
                name=name,
                kind=spec.kind,
                cmd=spec.cmd,
                status=status,
                duration_ms=duration_ms,
                stdout_tail=_tail(stdout),
                stderr_tail=_tail(stderr),
            )
        )
    return results
