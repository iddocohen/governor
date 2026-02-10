from __future__ import annotations

import importlib
import os
import re
import subprocess
import sys
import tempfile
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


def _coverage_command(settings: dict[str, Any]) -> list[str]:
    includes = settings.get("include") or ["lib", "tests"]
    omit = settings.get("omit") or []
    cmd = [sys.executable, "-m", "pytest", "-q"]
    for target in includes:
        cmd.extend(["--cov", str(target)])
    for pattern in omit:
        cmd.extend(["--cov-omit", str(pattern)])
    cmd.extend(["--cov-report", "term-missing:skip-covered"])
    return cmd


_COVERAGE_RE = re.compile(r"TOTAL\s+\d+\s+\d+\s+([0-9]+(?:\.[0-9]+)?)%")


def _parse_coverage(output: str) -> float | None:
    matches = _COVERAGE_RE.findall(output)
    if not matches:
        return None
    return float(matches[-1])


def _run_coverage_once(
    repo_root: str, env: dict[str, str], settings: dict[str, Any]
) -> tuple[bool, float | None, str]:
    cmd = _coverage_command(settings)
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    percent = _parse_coverage(output)
    return proc.returncode == 0, percent, output


def _coverage_from_worktree(
    repo_root: str, base_sha: str, env: dict[str, str], settings: dict[str, Any]
) -> tuple[bool, float | None, str]:
    with tempfile.TemporaryDirectory(prefix="governor-worktree-") as tmpdir:
        add = subprocess.run(
            ["git", "worktree", "add", "--detach", tmpdir, base_sha],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if add.returncode != 0:
            return False, None, add.stderr.strip() or add.stdout.strip()
        try:
            return _run_coverage_once(tmpdir, env, settings)
        finally:
            subprocess.run(
                ["git", "worktree", "remove", "--force", tmpdir],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )
            subprocess.run(
                ["git", "worktree", "prune"],
                cwd=repo_root,
                capture_output=True,
                text=True,
                check=False,
            )


def run_coverage(
    *,
    repo_root: str,
    intent: IntentConfig,
    config,
    base_sha: str,
    **_kwargs: Any,
) -> tuple[bool, str]:
    """Enforce coverage thresholds based on profile policy."""
    profile = config.diagnostics_profiles[intent.diagnostics_profile].data
    settings = profile.get("coverage", {})
    mode = str(settings.get("mode", "min"))
    threshold = float(settings.get("threshold", 0))
    allow_drop = float(settings.get("allow_drop", 0))

    env = dict(os.environ)
    env.update(config.env)

    ok, head_percent, head_output = _run_coverage_once(repo_root, env, settings)
    if not ok:
        return False, head_output.strip() or "Coverage run failed."
    if head_percent is None:
        return False, "Unable to parse coverage output."

    if mode == "no_decrease":
        base_ok, base_percent, base_output = _coverage_from_worktree(
            repo_root, base_sha, env, settings
        )
        if not base_ok:
            return False, base_output.strip() or "Unable to compute base coverage."
        if base_percent is None:
            return False, "Unable to parse base coverage output."
        if head_percent + allow_drop < base_percent:
            return (
                False,
                f"Coverage dropped: base {base_percent:.2f}% -> head {head_percent:.2f}%",
            )
        return True, f"Coverage stable: base {base_percent:.2f}% -> head {head_percent:.2f}%"

    if head_percent < threshold:
        return False, f"Coverage {head_percent:.2f}% is below threshold {threshold:.2f}%"
    return True, f"Coverage {head_percent:.2f}% meets threshold {threshold:.2f}%"


def run_gates(
    gate_names: list[str],
    gates: dict[str, Any],
    repo_root: str,
    env: dict[str, str],
    diff,
    intent: IntentConfig,
    config,
    *,
    base_sha: str,
    head_sha: str,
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
                    base_sha=base_sha,
                    head_sha=head_sha,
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
