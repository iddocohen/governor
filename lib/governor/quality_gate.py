from __future__ import annotations

import argparse
import os
import subprocess

from .diff import compute_diff

GATE_CONFIG = {
    "ruff_strict": {
        "args": [
            "ruff",
            "--select",
            "E,F,I,B,UP,C4,PLW,RET,SIM",
        ],
    },
    "docstrings": {
        "args": ["ruff", "--select", "D1", "--ignore", "D100,D104,D107"],
    },
    "complexity": {
        "args": ["ruff", "--select", "C90"],
    },
}


def _changed_py_files(base_sha: str, head_sha: str, repo_root: str) -> list[str]:
    """Return changed Python files between base and head within repo_root."""
    diff = compute_diff(base_sha, head_sha, repo_root=repo_root)
    return [p for p in diff.changed_files if p.endswith(".py")]


def _run_cmd(cmd: list[str]) -> int:
    """Run command, echo output, and return exit code."""
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.stdout:
        print(proc.stdout)
    if proc.stderr:
        print(proc.stderr)
    return proc.returncode


def run_gate(gate: str, base_sha: str, head_sha: str, repo_root: str) -> int:
    """Execute a configured gate against changed Python files."""
    if gate not in GATE_CONFIG:
        raise SystemExit(f"Unknown gate: {gate}")
    files = _changed_py_files(base_sha, head_sha, repo_root)
    if not files:
        print("No changed Python files; skipping gate")
        return 0
    cmd = GATE_CONFIG[gate]["args"] + files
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
