"""Path scope filters for diffs and file lists."""

from __future__ import annotations

import fnmatch
from collections.abc import Iterable

from governor.diff import DiffSummary


def _matches(path: str, patterns: Iterable[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def filter_diff(diff: DiffSummary, include: list[str], exclude: list[str]) -> DiffSummary:
    """Filter a diff summary by include/exclude glob patterns."""
    filtered_files = [
        path
        for path in diff.changed_files
        if _matches(path, include) and not _matches(path, exclude)
    ]
    file_stats = {path: diff.file_stats[path] for path in filtered_files if path in diff.file_stats}
    added_lines = {path: diff.added_lines.get(path, set()) for path in filtered_files}
    removed_lines = {path: diff.removed_lines.get(path, set()) for path in filtered_files}
    total_added = sum(stats[0] for stats in file_stats.values())
    total_removed = sum(stats[1] for stats in file_stats.values())
    return DiffSummary(
        changed_files=filtered_files,
        total_added=total_added,
        total_removed=total_removed,
        file_stats=file_stats,
        added_lines=added_lines,
        removed_lines=removed_lines,
    )


def filter_paths(paths: list[str], include: list[str], exclude: list[str]) -> list[str]:
    """Filter paths by include/exclude glob patterns."""
    return [path for path in paths if _matches(path, include) and not _matches(path, exclude)]


def path_allowed(path: str, allowed: list[str], forbidden: list[str]) -> bool:
    """Return True if path is allowed by allowed/forbidden patterns."""
    if allowed and not _matches(path, allowed):
        return False
    if forbidden and _matches(path, forbidden):
        return False
    return True
