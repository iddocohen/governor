from __future__ import annotations

import dataclasses
import subprocess
from typing import List


@dataclasses.dataclass
class DiffResult:
    changed_files: List[str]
    total_added: int
    total_removed: int

    @property
    def total_lines(self) -> int:
        return self.total_added + self.total_removed


def compute_diff(base_sha: str, head_sha: str, repo_root: str = ".") -> DiffResult:
    """Return deterministic diff stats between two commits."""
    cmd = ["git", "diff", "--numstat", base_sha, head_sha]
    proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            f"git diff failed (exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
        )
    changed_files: List[str] = []
    total_added = 0
    total_removed = 0
    for line in proc.stdout.strip().splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_str, removed_str, path = parts
        added = int(added_str) if added_str.isdigit() else 0
        removed = int(removed_str) if removed_str.isdigit() else 0
        total_added += added
        total_removed += removed
        changed_files.append(path)
    return DiffResult(changed_files=changed_files, total_added=total_added, total_removed=total_removed)
