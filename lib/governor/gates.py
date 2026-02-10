"""Gate execution and deterministic checks."""

from __future__ import annotations

import importlib
import logging
import subprocess
import time
from typing import Any

from governor.config import Config
from governor.diff import DiffSummary
from governor.evidence import GateResult
from governor.gate_coverage import run_coverage as _run_coverage
from governor.gate_pyright import run_pyright as _run_pyright
from governor.gate_utils import with_repo_venv
from governor.intent import IntentConfig


class GateError(RuntimeError):
    """Raised when gate execution fails unexpectedly."""


LOGGER = logging.getLogger(__name__)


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


def _budget_issues(diff: DiffSummary, budgets: dict[str, Any]) -> list[str]:
    checks = [
        ("files changed", len(diff.changed_files), budgets.get("max_files_changed")),
        ("lines changed", diff.total_lines, budgets.get("max_lines_changed")),
        ("lines added", diff.total_added, budgets.get("max_lines_added")),
        ("lines removed", diff.total_removed, budgets.get("max_lines_removed")),
    ]
    issues: list[str] = []
    for label, actual, limit in checks:
        if limit is None:
            continue
        if actual > int(limit):
            issues.append(f"{label} {actual} > {limit}")
    return issues


def _path_issues(diff: DiffSummary, intent: IntentConfig) -> list[str]:
    if not (intent.allowed_paths or intent.forbidden_paths):
        return []
    from governor.scope import path_allowed

    return [
        f"path not allowed by intent: {path}"
        for path in diff.changed_files
        if not path_allowed(path, intent.allowed_paths, intent.forbidden_paths)
    ]


def run_diff_budgets(
    *, diff: DiffSummary, intent: IntentConfig, **_kwargs: Any
) -> tuple[bool, str]:
    """Enforce diff budget limits from intent configuration."""
    issues = _budget_issues(diff, intent.diff_budgets)
    issues.extend(_path_issues(diff, intent))
    if issues:
        return False, "Diff budgets exceeded: " + "; ".join(issues)
    return True, ""


def run_pyright(
    *,
    repo_root: str,
    intent: IntentConfig,
    config: Config,
    **_kwargs: Any,
) -> tuple[bool, str]:
    """Run pyright with the profile-specific configuration."""
    return _run_pyright(repo_root=repo_root, intent=intent, config=config)


def run_coverage(
    *,
    repo_root: str,
    intent: IntentConfig,
    config: Config,
    base_sha: str,
    **_kwargs: Any,
) -> tuple[bool, str]:
    """Enforce coverage thresholds based on profile policy."""
    return _run_coverage(
        repo_root=repo_root,
        intent=intent,
        config=config,
        base_sha=base_sha,
    )


def run_gates(
    gate_names: list[str],
    gates: dict[str, Any],
    repo_root: str,
    env: dict[str, str],
    diff: DiffSummary,
    intent: IntentConfig,
    config: Config,
    *,
    base_sha: str,
    head_sha: str,
) -> list[GateResult]:
    """Run gates in order and return results."""
    results: list[GateResult] = []
    gate_env = with_repo_venv(env, repo_root)
    for name in gate_names:
        spec = _gate_spec(name, gates)
        results.append(
            _run_gate(
                name,
                spec,
                repo_root,
                gate_env,
                diff,
                intent,
                config,
                base_sha,
                head_sha,
            )
        )
    return results


def _gate_spec(name: str, gates: dict[str, Any]):
    if name not in gates:
        raise GateError(f"Gate '{name}' not defined")
    return gates[name]


def _run_gate(
    name: str,
    spec,
    repo_root: str,
    env: dict[str, str],
    diff: DiffSummary,
    intent: IntentConfig,
    config: Config,
    base_sha: str,
    head_sha: str,
) -> GateResult:
    start = time.perf_counter()
    stdout, stderr, status = _execute_gate(
        spec,
        repo_root,
        env,
        diff,
        intent,
        config,
        base_sha,
        head_sha,
    )
    duration_ms = int((time.perf_counter() - start) * 1000)
    return GateResult(
        name=name,
        kind=spec.kind,
        cmd=spec.cmd,
        status=status,
        duration_ms=duration_ms,
        stdout_tail=_tail(stdout),
        stderr_tail=_tail(stderr),
    )


def _execute_gate(
    spec,
    repo_root: str,
    env: dict[str, str],
    diff: DiffSummary,
    intent: IntentConfig,
    config: Config,
    base_sha: str,
    head_sha: str,
) -> tuple[str, str, str]:
    if spec.kind == "shell":
        return _execute_shell_gate(spec, repo_root, env)
    if spec.kind == "python":
        return _execute_python_gate(spec, repo_root, env, diff, intent, config, base_sha, head_sha)
    raise GateError(f"Unknown gate kind: {spec.kind}")


def _execute_shell_gate(spec, repo_root: str, env: dict[str, str]) -> tuple[str, str, str]:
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
    status = "pass" if proc.returncode == 0 else "fail"
    return stdout, stderr, status


def _execute_python_gate(
    spec,
    repo_root: str,
    env: dict[str, str],
    diff: DiffSummary,
    intent: IntentConfig,
    config: Config,
    base_sha: str,
    head_sha: str,
) -> tuple[str, str, str]:
    try:
        func = _import_callable(spec.cmd)
        ok, message = func(
            repo_root=repo_root,
            diff=diff,
            intent=intent,
            config=config,
            base_sha=base_sha,
            head_sha=head_sha,
        )
        stdout = message or ""
        status = "pass" if ok else "fail"
        return stdout, "", status
    except Exception as exc:
        LOGGER.error("Python gate '%s' failed: %s", spec.cmd, exc)
        return "", str(exc), "fail"
