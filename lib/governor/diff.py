from __future__ import annotations

import dataclasses
import subprocess


@dataclasses.dataclass
class DiffResult:
    """Summary of diff stats between two commits."""

    changed_files: list[str]
    total_added: int
    total_removed: int
    changed_lines: dict[str, set[int]]
    file_stats: dict[str, tuple[int, int]]

    @property
    def total_lines(self) -> int:
        """Total lines changed (added + removed)."""
        return self.total_added + self.total_removed


def compute_diff(base_sha: str, head_sha: str, repo_root: str = ".") -> DiffResult:
    """Return deterministic diff stats between two commits."""
    cmd = ["git", "diff", "--numstat", base_sha, head_sha]
    proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"git diff failed (exit {proc.returncode}): {message}")
    changed_files: list[str] = []
    total_added = 0
    total_removed = 0
    file_stats: dict[str, tuple[int, int]] = {}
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
        file_stats[path] = (added, removed)
    return DiffResult(
        changed_files=changed_files,
        total_added=total_added,
        total_removed=total_removed,
        changed_lines=_collect_changed_lines(base_sha, head_sha, changed_files, repo_root),
        file_stats=file_stats,
    )


def _collect_changed_lines(
    base_sha: str, head_sha: str, files: list[str], repo_root: str
) -> dict[str, set[int]]:
    """Collect changed line numbers per file using unified=0 diff."""
    if not files:
        return {}
    cmd = ["git", "diff", "--unified=0", base_sha, head_sha, "--", *files]
    proc = subprocess.run(cmd, cwd=repo_root, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        message = proc.stderr.strip() or proc.stdout.strip()
        raise RuntimeError(f"git diff failed (exit {proc.returncode}): {message}")
    line_map: dict[str, set[int]] = {}
    current_file = None
    for line in proc.stdout.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:].strip()
            line_map.setdefault(current_file, set())
        elif line.startswith("@@"):
            if current_file is None:
                continue
            # Example: @@ -1,2 +3,4 @@
            try:
                header = line.split("+", 1)[1]
                head_part = header.split(" ", 1)[0]
                start_str, _, count_str = head_part.partition(",")
                start = int(start_str.lstrip("+"))
                count = int(count_str) if count_str else 1
                for i in range(start, start + count):
                    line_map[current_file].add(i)
            except Exception:
                continue
    return line_map
