"""Coverage gate implementation."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from typing import Any

from governor.config import Config
from governor.gate_utils import with_repo_venv
from governor.intent import IntentConfig

_COVERAGE_RE = re.compile(r"TOTAL\s+\d+\s+\d+\s+([0-9]+(?:\.[0-9]+)?)%")


def coverage_command(settings: dict[str, Any]) -> list[str]:
    """Build the coverage command for pytest."""
    includes = settings.get("include") or ["lib", "tests"]
    omit = settings.get("omit") or []
    cmd = [sys.executable, "-m", "pytest", "-q"]
    for target in includes:
        cmd.extend(["--cov", str(target)])
    for pattern in omit:
        cmd.extend(["--cov-omit", str(pattern)])
    cmd.extend(["--cov-report", "term-missing:skip-covered"])
    return cmd


def parse_coverage(output: str) -> float | None:
    """Parse the TOTAL coverage percentage from pytest output."""
    matches = _COVERAGE_RE.findall(output)
    if not matches:
        return None
    return float(matches[-1])


def _run_coverage_once(
    repo_root: str, env: dict[str, str], settings: dict[str, Any]
) -> tuple[bool, float | None, str]:
    cmd = coverage_command(settings)
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    percent = parse_coverage(output)
    return proc.returncode == 0, percent, output


def _with_pythonpath(env: dict[str, str], lib_path: str) -> dict[str, str]:
    updated = dict(env)
    existing = updated.get("PYTHONPATH")
    if existing:
        updated["PYTHONPATH"] = f"{lib_path}{os.pathsep}{existing}"
    else:
        updated["PYTHONPATH"] = lib_path
    return updated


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
            work_env = _with_pythonpath(env, os.path.join(tmpdir, "lib"))
            return _run_coverage_once(tmpdir, work_env, settings)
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


def _coverage_min(head_percent: float, threshold: float) -> tuple[bool, str]:
    if head_percent < threshold:
        return False, f"Coverage {head_percent:.2f}% is below threshold {threshold:.2f}%"
    return True, f"Coverage {head_percent:.2f}% meets threshold {threshold:.2f}%"


def _coverage_no_decrease(
    repo_root: str,
    base_sha: str,
    env: dict[str, str],
    settings: dict[str, Any],
    head_percent: float,
    allow_drop: float,
) -> tuple[bool, str]:
    base_ok, base_percent, base_output = _coverage_from_worktree(
        repo_root, base_sha, env, settings
    )
    if not base_ok:
        return False, base_output.strip() or "Unable to compute base coverage."
    if base_percent is None:
        return False, "Unable to parse base coverage output."
    if head_percent + allow_drop < base_percent:
        return False, f"Coverage dropped: base {base_percent:.2f}% -> head {head_percent:.2f}%"
    return True, f"Coverage stable: base {base_percent:.2f}% -> head {head_percent:.2f}%"


def run_coverage(
    *,
    repo_root: str,
    intent: IntentConfig,
    config: Config,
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
    env = with_repo_venv(env, repo_root)
    env = _with_pythonpath(env, os.path.join(repo_root, "lib"))

    ok, head_percent, head_output = _run_coverage_once(repo_root, env, settings)
    if not ok:
        return False, head_output.strip() or "Coverage run failed."
    if head_percent is None:
        return False, "Unable to parse coverage output."

    if mode == "no_decrease":
        return _coverage_no_decrease(
            repo_root, base_sha, env, settings, head_percent, allow_drop
        )

    return _coverage_min(head_percent, threshold)
