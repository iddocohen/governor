"""Refactor-like detection tests."""

from __future__ import annotations

import subprocess
from pathlib import Path

from governor.diagnostics.refactor import collect_refactor_diagnostics
from governor.diff import compute_diff


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def test_refactor_like_and_hotspot(tmp_path: Path) -> None:
    """Detect refactor-like rename and hotspot warning."""
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test User")

    file_path = tmp_path / "lib" / "sample.py"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("value=1\n", encoding="utf-8")
    _git(tmp_path, "add", "lib/sample.py")
    _git(tmp_path, "commit", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    _git(tmp_path, "mv", "lib/sample.py", "lib/sample_renamed.py")
    _git(tmp_path, "add", "lib/sample_renamed.py")
    _git(tmp_path, "commit", "-m", "head")
    head = _git(tmp_path, "rev-parse", "HEAD")

    diff = compute_diff(base, head, repo_root=str(tmp_path))
    diagnostics, refactor_like = collect_refactor_diagnostics(
        repo_root=str(tmp_path),
        base_sha=base,
        head_sha=head,
        diff=diff,
        settings={"enable": True, "severity": "info"},
        hotspots=["lib/**"],
    )
    codes = {diag.code for diag in diagnostics}
    assert refactor_like is True
    assert "GOV_REFACTOR_LIKE" in codes
    assert "GOV_REFACTOR_HOTSPOT" in codes
