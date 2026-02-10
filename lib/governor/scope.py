from __future__ import annotations

from collections.abc import Iterable
from pathlib import PurePosixPath

from .diff import DiffResult


def _normalize_path(path: str) -> str:
    """Normalize a path to POSIX separators."""
    return path.replace("\\", "/")


def _candidate_paths(path: str) -> list[str]:
    """Return candidate paths for matching include patterns."""
    normalized = _normalize_path(path)
    candidates = [normalized]
    if normalized.startswith("lib/"):
        candidates.append(normalized[len("lib/") :])
    return candidates


def _matches_any(path: str, patterns: Iterable[str]) -> bool:
    """Return True when any pattern matches the path."""
    for pattern in patterns:
        for candidate in _candidate_paths(path):
            if PurePosixPath(candidate).match(pattern):
                return True
    return False


def in_scope(path: str, include: list[str], exclude: list[str]) -> bool:
    """Return True when a path is included and not excluded."""
    if include and not _matches_any(path, include):
        return False
    if exclude and _matches_any(path, exclude):
        return False
    return True


def filter_diff(diff: DiffResult, include: list[str], exclude: list[str]) -> DiffResult:
    """Filter a DiffResult to only include in-scope files."""
    scoped_files = [path for path in diff.changed_files if in_scope(path, include, exclude)]
    scoped_stats = {path: diff.file_stats[path] for path in scoped_files if path in diff.file_stats}
    total_added = sum(stats[0] for stats in scoped_stats.values())
    total_removed = sum(stats[1] for stats in scoped_stats.values())
    scoped_lines = {path: diff.changed_lines.get(path, set()) for path in scoped_files}
    return DiffResult(
        changed_files=scoped_files,
        total_added=total_added,
        total_removed=total_removed,
        changed_lines=scoped_lines,
        file_stats=scoped_stats,
    )
