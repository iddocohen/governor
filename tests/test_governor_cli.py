from __future__ import annotations

import os
import textwrap
from pathlib import Path

from governor import run as gov_run
from governor.diff import DiffResult
from governor.gates import GateResult
from governor.outputs import OUTPUTS_PATH, OutputStore
from governor.policy import PolicyResult


def _write_task(tmp_path: Path) -> Path:
    """Write a minimal task file to disk."""
    task_path = tmp_path / "task.md"
    task_path.write_text(
        textwrap.dedent(
            """
            ---
            task_id: T-CLI
            title: CLI test
            risk_level: low
            allowed_paths: []
            forbidden_paths: []
            required_gates: [tests]
            optional_gates: []
            acceptance_criteria: [ok]
            outputs: {}
            ---
            body
            """
        ).strip()
    )
    return task_path


def _fake_compute_diff(called: dict) -> callable:
    """Return a fake compute_diff implementation."""

    def _inner(base_sha, head_sha, repo_root="."):
        """Record inputs and return a deterministic diff."""
        called["diff"] = (base_sha, head_sha, repo_root)
        return DiffResult(
            changed_files=["f.py"],
            total_added=1,
            total_removed=0,
            changed_lines={"f.py": {1}},
        )

    return _inner


def _fake_evaluate_policy(called: dict) -> callable:
    """Return a fake evaluate_policy implementation."""

    def _inner(task, diff, config, repo_root="."):
        """Record inputs and return a passing policy."""
        called["policy"] = (task.task_id, repo_root)
        return PolicyResult(passed=True, reasons=[], warnings=[])

    return _inner


def _fake_run_gates(called: dict) -> callable:
    """Return a fake run_gates implementation."""

    def _inner(required, config_gates, repo_root=".", optional=None):
        """Record inputs and return a passing gate."""
        called["gates"] = (required, optional, repo_root)
        return [GateResult("tests", "pytest", 0, "", "")], True

    return _inner


def _fake_write_evidence(called: dict, tmp_path: Path) -> callable:
    """Return a fake write_evidence implementation."""

    def _inner(**kwargs):
        """Record inputs and write a placeholder file."""
        called["evidence"] = kwargs
        path = tmp_path / "evidence.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    return _inner


def _fake_output_store_load(tmp_path: Path) -> classmethod:
    """Return a fake OutputStore.load implementation."""

    def _inner(cls, path: str = OUTPUTS_PATH):
        """Return an output store in tmp_path."""
        return OutputStore(path=str(tmp_path / "outputs.json"))

    return classmethod(_inner)


def test_cli_parses_expected_flags(monkeypatch):
    """CLI should accept task/base/head/repo-root inputs deterministically."""
    captured = {}

    def fake_run_governor(task_path, base_sha, head_sha, repo_root, render_only):
        """Capture governor CLI inputs."""
        captured.update(
            {
                "task_path": task_path,
                "base_sha": base_sha,
                "head_sha": head_sha,
                "repo_root": repo_root,
                "render_only": render_only,
            }
        )
        return 0

    monkeypatch.setattr(gov_run, "run_governor", fake_run_governor)
    exit_code = gov_run.main(
        [
            "--task",
            "tasks/SELF-GOVERN.md",
            "--base-sha",
            "BASE",
            "--head-sha",
            "HEAD",
            "--repo-root",
            "/tmp/repo",
            "--render-only",
        ]
    )
    assert exit_code == 0
    assert captured["task_path"] == "tasks/SELF-GOVERN.md"
    assert captured["base_sha"] == "BASE"
    assert captured["head_sha"] == "HEAD"
    assert captured["repo_root"] == "/tmp/repo"
    assert captured["render_only"] is True


def test_run_governor_invokes_diff_gates_and_evidence(monkeypatch, tmp_path):
    """run_governor should compute diff, run gates, and emit evidence."""
    task_path = _write_task(tmp_path)
    called = {}
    monkeypatch.delenv("GOV_BASE_SHA", raising=False)
    monkeypatch.delenv("GOV_HEAD_SHA", raising=False)

    monkeypatch.setattr(gov_run, "compute_diff", _fake_compute_diff(called))
    monkeypatch.setattr(gov_run, "evaluate_policy", _fake_evaluate_policy(called))
    monkeypatch.setattr(gov_run, "run_gates", _fake_run_gates(called))
    monkeypatch.setattr(gov_run, "write_evidence", _fake_write_evidence(called, tmp_path))
    monkeypatch.setattr(OutputStore, "load", _fake_output_store_load(tmp_path))

    exit_code = gov_run.run_governor(
        task_path=str(task_path),
        base_sha="BASE123",
        head_sha="HEAD456",
        repo_root=str(tmp_path),
        render_only=False,
    )

    assert exit_code == 0
    assert called["diff"] == ("BASE123", "HEAD456", str(tmp_path))
    assert called["gates"][0] == ["tests"]
    assert called["gates"][2] == str(tmp_path)
    assert called["evidence"]["inputs"].outputs_path.endswith("outputs.json")
    assert (tmp_path / "outputs.json").exists()
    assert os.environ["GOV_BASE_SHA"] == "BASE123"
    assert os.environ["GOV_HEAD_SHA"] == "HEAD456"
    assert os.environ["GOV_TASK_ID"] == "T-CLI"
