"""Diff computation tests."""

from __future__ import annotations

from pathlib import Path

from governor.diff import compute_diff
from tests.helpers import run_git


def test_compute_diff(tmp_path: Path) -> None:
    """Compute diff stats between two commits."""
    run_git(tmp_path, "init")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")

    file_path = tmp_path / "sample.py"
    file_path.write_text("def a():\n    return 1\n", encoding="utf-8")
    run_git(tmp_path, "add", "sample.py")
    run_git(tmp_path, "commit", "-m", "base")
    base = run_git(tmp_path, "rev-parse", "HEAD")

    file_path.write_text("def a():\n    return 1\n\n\ndef b():\n    return 2\n", encoding="utf-8")
    run_git(tmp_path, "add", "sample.py")
    run_git(tmp_path, "commit", "-m", "head")
    head = run_git(tmp_path, "rev-parse", "HEAD")

    diff = compute_diff(base, head, repo_root=str(tmp_path))
    assert diff.changed_files == ["sample.py"]
    assert diff.total_added > 0
    assert diff.added_lines["sample.py"]
