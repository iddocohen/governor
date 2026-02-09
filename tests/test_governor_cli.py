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

    def fake_compute_diff(base_sha, head_sha, repo_root="."):
        """Return a deterministic diff result."""
        called["diff"] = (base_sha, head_sha, repo_root)
        return DiffResult(
            changed_files=["f.py"],
            total_added=1,
            total_removed=0,
            changed_lines={"f.py": {1}},
        )

    def fake_evaluate_policy(task, diff, config, repo_root="."):
        """Return a passing policy result."""
        called["policy"] = (task.task_id, repo_root)
        return PolicyResult(passed=True, reasons=[], warnings=[])

    def fake_run_gates(required, config_gates, repo_root=".", optional=None):
        """Return a passing gate result."""
        called["gates"] = (required, optional, repo_root)
        return [GateResult("tests", "pytest", 0, "", "")], True

    def fake_write_evidence(**kwargs):
        """Capture evidence write input."""
        called["evidence"] = kwargs
        path = tmp_path / "evidence.json"
        path.write_text("{}", encoding="utf-8")
        return str(path)

    def fake_load(cls, path: str = OUTPUTS_PATH):
        """Return a temporary output store."""
        return OutputStore(path=str(tmp_path / "outputs.json"))

    monkeypatch.setattr(gov_run, "compute_diff", fake_compute_diff)
    monkeypatch.setattr(gov_run, "evaluate_policy", fake_evaluate_policy)
    monkeypatch.setattr(gov_run, "run_gates", fake_run_gates)
    monkeypatch.setattr(gov_run, "write_evidence", fake_write_evidence)
    monkeypatch.setattr(OutputStore, "load", classmethod(fake_load))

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
    assert called["evidence"]["outputs_path"].endswith("outputs.json")
    assert (tmp_path / "outputs.json").exists()
    assert os.environ["GOV_BASE_SHA"] == "BASE123"
    assert os.environ["GOV_HEAD_SHA"] == "HEAD456"
