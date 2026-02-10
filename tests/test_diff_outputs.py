from __future__ import annotations

import subprocess
from pathlib import Path

from governor.diff import compute_diff
from governor.outputs import OutputStore


def _git(cwd: Path, *args: str) -> str:
    """Run a git command and return stdout."""
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    )
    return proc.stdout.strip()


def _init_repo(repo: Path) -> None:
    """Initialize a git repo with user identity."""
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test User")


def test_compute_diff(tmp_path: Path) -> None:
    """Compute diff stats between two commits."""
    _init_repo(tmp_path)
    mod = tmp_path / "mod.py"
    mod.write_text("def a():\n    return 1\n", encoding="utf-8")
    _git(tmp_path, "add", "mod.py")
    _git(tmp_path, "commit", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    mod.write_text("def a():\n    return 1\n\n\ndef b():\n    return 2\n", encoding="utf-8")
    _git(tmp_path, "add", "mod.py")
    _git(tmp_path, "commit", "-m", "head")
    head = _git(tmp_path, "rev-parse", "HEAD")

    diff = compute_diff(base, head, repo_root=str(tmp_path))
    assert diff.changed_files == ["mod.py"]
    assert diff.total_added >= 2
    assert diff.total_removed >= 0
    assert diff.changed_lines["mod.py"]


def test_output_store_roundtrip(tmp_path: Path) -> None:
    """Persist and reload the output store."""
    path = tmp_path / ".governor" / "outputs.json"
    store = OutputStore.load(str(path))
    store.set_run_id("run-1")
    store.update_task_outputs("TASK-1", {"answer": 42})
    store.save()

    loaded = OutputStore.load(str(path))
    assert loaded.run_id == "run-1"
    assert loaded.outputs["TASK-1"]["answer"] == 42
