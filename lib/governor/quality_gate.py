from __future__ import annotations

import argparse
import os
import subprocess

from .config import load_config
from .diff import compute_diff
from .slop_checks import public_symbol_issues, slop_diff_issues

GATE_CONFIG = {
    "ruff_strict": {
        "args": [
            "ruff",
            "--select",
            "E,F,I,B,UP,C4,PLW,RET,SIM,ARG,DTZ,PIE,RUF,ISC,ICN",
        ],
    },
    "docstrings": {
        "args": ["ruff", "--select", "D1", "--ignore", "D100,D104,D107"],
    },
    "complexity": {
        "args": ["ruff", "--select", "C90"],
    },
    "doc_public_symbols": {
        "custom": "public_api",
    },
    "slop_diff_heuristics": {
        "custom": "slop_diff",
    },
}


def _changed_py_files(diff) -> list[str]:
    """Return changed Python files between base and head within repo_root."""
    return [p for p in diff.changed_files if p.endswith(".py")]


def _run_cmd(cmd: list[str]) -> int:
    """Run command, echo output, and return exit code."""
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.stdout:
        print(proc.stdout)
    if proc.stderr:
        print(proc.stderr)
    return proc.returncode


def _merge_settings(base: dict | None, override: dict | None) -> dict:
    """Merge override settings into base settings."""
    merged: dict = {}
    if base:
        merged.update(base)
    if override:
        merged.update(override)
    return merged


def _task_settings(task_id: str | None, config) -> dict:
    """Return merged task settings for a task id."""
    if not task_id:
        return {}
    tasks = config.tasks if config.tasks is not None else {}
    if task_id not in tasks:
        return {}
    spec = tasks.get(task_id)
    spec = dict(spec) if spec else {}
    merged = config.task_defaults if config.task_defaults is not None else {}
    merged = dict(merged)
    risk_profile = spec.get("risk_profile")
    if risk_profile:
        profiles = config.risk_profiles if config.risk_profiles is not None else {}
        profile = profiles.get(risk_profile)
        if profile:
            merged.update(profile)
    merged.update(spec)
    return merged


def _run_custom_gate(custom: str, diff, repo_root: str, config) -> int:
    """Run custom gate logic for diff-scoped checks."""
    task_settings = _task_settings(os.environ.get("GOV_TASK_ID"), config)
    if custom == "public_api":
        settings = _merge_settings(config.public_api, task_settings.get("public_api"))
        issues = public_symbol_issues(diff, repo_root, settings)
    elif custom == "slop_diff":
        settings = _merge_settings(
            config.slop_diff_heuristics, task_settings.get("slop_diff_heuristics")
        )
        issues = slop_diff_issues(diff, repo_root, settings)
    else:
        raise SystemExit(f"Unknown custom gate: {custom}")
    if not issues:
        print("No issues detected; gate passed")
        return 0
    for issue in issues:
        print(issue)
    return 1


def run_gate(gate: str, base_sha: str, head_sha: str, repo_root: str) -> int:
    """Execute a configured gate against changed Python files."""
    if gate not in GATE_CONFIG:
        raise SystemExit(f"Unknown gate: {gate}")
    diff = compute_diff(base_sha, head_sha, repo_root=repo_root)
    config = load_config()
    entry = GATE_CONFIG[gate]
    if "custom" in entry:
        return _run_custom_gate(entry["custom"], diff, repo_root, config)
    files = _changed_py_files(diff)
    if not files:
        print("No changed Python files; skipping gate")
        return 0
    cmd = entry["args"] + files
    return _run_cmd(cmd)


def main(argv: list[str] | None = None) -> int:
    """CLI entry to run a single quality gate, reading SHAs from env."""
    parser = argparse.ArgumentParser(description="Run Governor quality gate on changed files")
    parser.add_argument("--gate", required=True, choices=GATE_CONFIG.keys())
    parser.add_argument("--repo-root", default=".")
    args = parser.parse_args(argv)

    base_sha = os.environ.get("GOV_BASE_SHA")
    head_sha = os.environ.get("GOV_HEAD_SHA")
    if not base_sha or not head_sha:
        raise SystemExit("GOV_BASE_SHA and GOV_HEAD_SHA env vars are required")

    return run_gate(args.gate, base_sha, head_sha, args.repo_root)


if __name__ == "__main__":
    raise SystemExit(main())
