from __future__ import annotations

import dataclasses
import subprocess
from pathlib import Path


@dataclasses.dataclass
class DiffSummary:
    """Summary of diff stats between two commits."""

    changed_files: list[str]
    total_added: int
    total_removed: int
    file_stats: dict[str, tuple[int, int]]
    added_lines: dict[str, set[int]]
    removed_lines: dict[str, set[int]]

    @property
    def total_lines(self) -> int:
        """Total lines changed (added + removed)."""
        return self.total_added + self.total_removed


def _run_git(repo_root: str, args: list[str]) -> subprocess.CompletedProcess:
    """Run a git command and return the process."""
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _parse_numstat(output: str) -> tuple[list[str], dict[str, tuple[int, int]], int, int]:
    """Parse git diff --numstat output."""
    changed_files: list[str] = []
    file_stats: dict[str, tuple[int, int]] = {}
    total_added = 0
    total_removed = 0
    for line in output.strip().splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        added_str, removed_str, path = parts
        added = int(added_str) if added_str.isdigit() else 0
        removed = int(removed_str) if removed_str.isdigit() else 0
        changed_files.append(path)
        file_stats[path] = (added, removed)
        total_added += added
        total_removed += removed
    return sorted(changed_files), file_stats, total_added, total_removed


def _parse_hunk_header(line: str) -> tuple[int, int, int, int] | None:
    """Parse a unified diff hunk header."""
    if not line.startswith("@@"):
        return None
    parts = [part for part in line.split(" ") if part]
    old_part = next((part for part in parts if part.startswith("-")), "")
    new_part = next((part for part in parts if part.startswith("+")), "")
    old_start, old_count = _parse_range(old_part[1:])
    new_start, new_count = _parse_range(new_part[1:])
    if old_start is None or new_start is None:
        return None
    return old_start, old_count, new_start, new_count


def _parse_range(part: str) -> tuple[int | None, int]:
    """Parse a diff range like '10,2' or '10'."""
    if not part:
        return None, 0
    start_str, _, count_str = part.partition(",")
    try:
        start = int(start_str)
    except ValueError:
        return None, 0
    count = 1
    if count_str:
        try:
            count = int(count_str)
        except ValueError:
            count = 1
    return start, count


def _parse_changed_lines(output: str) -> tuple[dict[str, set[int]], dict[str, set[int]]]:
    """Parse git diff output into added/removed line maps."""
    added_lines: dict[str, set[int]] = {}
    removed_lines: dict[str, set[int]] = {}
    current_file = None
    old_line = 0
    new_line = 0
    for line in output.splitlines():
        file_path = _parse_file_header(line)
        if file_path is not None:
            current_file = file_path
            added_lines.setdefault(current_file, set())
            removed_lines.setdefault(current_file, set())
            continue
        if line.startswith("@@"):
            parsed = _parse_hunk_header(line)
            if parsed:
                old_line, _old_count, new_line, _new_count = parsed
            continue
        if current_file is None:
            continue
        old_line, new_line = _apply_line_delta(
            line, current_file, old_line, new_line, added_lines, removed_lines
        )
    return added_lines, removed_lines


def _parse_file_header(line: str) -> str | None:
    if line.startswith("+++ b/"):
        return line[6:].strip()
    return None


def _apply_line_delta(
    line: str,
    current_file: str,
    old_line: int,
    new_line: int,
    added_lines: dict[str, set[int]],
    removed_lines: dict[str, set[int]],
) -> tuple[int, int]:
    if line.startswith("+") and not line.startswith("+++ "):
        added_lines[current_file].add(new_line)
        return old_line, new_line + 1
    if line.startswith("-") and not line.startswith("--- "):
        removed_lines[current_file].add(old_line)
        return old_line + 1, new_line
    if line.startswith(" ") or line == "":
        return old_line + 1, new_line + 1
    return old_line, new_line


def compute_diff(base_sha: str, head_sha: str, repo_root: str = ".") -> DiffSummary:
    """Return deterministic diff stats between two commits."""
    numstat = _run_git(repo_root, ["diff", "--numstat", base_sha, head_sha])
    if numstat.returncode != 0:
        message = numstat.stderr.strip() or numstat.stdout.strip()
        raise RuntimeError(f"git diff --numstat failed: {message}")
    changed_files, file_stats, total_added, total_removed = _parse_numstat(numstat.stdout)

    diff = _run_git(repo_root, ["diff", "--unified=0", base_sha, head_sha])
    if diff.returncode != 0:
        message = diff.stderr.strip() or diff.stdout.strip()
        raise RuntimeError(f"git diff failed: {message}")
    added_lines, removed_lines = _parse_changed_lines(diff.stdout)
    return DiffSummary(
        changed_files=changed_files,
        total_added=total_added,
        total_removed=total_removed,
        file_stats=file_stats,
        added_lines=added_lines,
        removed_lines=removed_lines,
    )


def read_file_at_commit(repo_root: str, sha: str, path: str) -> str | None:
    """Read file content at a given commit SHA."""
    proc = subprocess.run(
        ["git", "show", f"{sha}:{path}"],
        cwd=repo_root,
        capture_output=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    data = proc.stdout
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def list_tracked_files(repo_root: str, suffix: str | None = None) -> list[str]:
    """Return tracked files in the repo, optionally filtered by suffix."""
    proc = _run_git(repo_root, ["ls-files"])
    if proc.returncode != 0:
        return []
    files = [line.strip() for line in proc.stdout.splitlines() if line.strip()]
    if suffix:
        files = [path for path in files if path.endswith(suffix)]
    return sorted(files)


def list_renames(repo_root: str, base_sha: str, head_sha: str) -> list[tuple[str, str]]:
    """Return list of renames detected between base and head."""
    proc = _run_git(repo_root, ["diff", "--name-status", "-M", base_sha, head_sha])
    if proc.returncode != 0:
        return []
    renames: list[tuple[str, str]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if parts and parts[0].startswith("R") and len(parts) >= 3:
            renames.append((parts[1], parts[2]))
    return renames


def whitespace_only_change(repo_root: str, base_sha: str, head_sha: str) -> bool:
    """Return True if changes are whitespace-only."""
    proc = _run_git(repo_root, ["diff", "--ignore-all-space", "--name-only", base_sha, head_sha])
    if proc.returncode != 0:
        return False
    return proc.stdout.strip() == ""


def file_exists(repo_root: str, path: str) -> bool:
    """Return True if a file exists under repo_root."""
    return Path(repo_root, path).exists()
