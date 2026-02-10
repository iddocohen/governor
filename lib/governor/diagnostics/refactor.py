"""Diagnostics for refactor-like change detection."""

from __future__ import annotations

import fnmatch
from typing import Any

from governor.diagnostics.model import Diagnostic
from governor.diff import DiffSummary, list_renames, whitespace_only_change


def _matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def _rename_ratio(renames: list[tuple[str, str]], files_changed: int) -> float:
    if files_changed <= 0:
        return 0.0
    return len(renames) / files_changed


def _refactor_like(
    repo_root: str, base_sha: str, head_sha: str, diff: DiffSummary
) -> tuple[bool, float, bool]:
    renames = list_renames(repo_root, base_sha, head_sha)
    rename_ratio = _rename_ratio(renames, len(diff.changed_files))
    formatting_only = whitespace_only_change(repo_root, base_sha, head_sha)
    return formatting_only or rename_ratio >= 0.6, rename_ratio, formatting_only


def _refactor_diagnostics(severity: str) -> Diagnostic:
    return Diagnostic(
        code="GOV_REFACTOR_LIKE",
        severity=severity,
        category="maintainability",
        message="Refactor-like change detected; diagnostics may be noisy",
        fix="Review change intent and ensure functional changes are covered by tests.",
        location=None,
        evidence=["refactor"],
    )


def _hotspot_diagnostic(severity: str) -> Diagnostic:
    return Diagnostic(
        code="GOV_REFACTOR_HOTSPOT",
        severity=severity,
        category="risk",
        message="Refactor-like change in hotspot area",
        fix="Consider additional validation or targeted tests.",
        location=None,
        evidence=["refactor"],
    )


def collect_refactor_diagnostics(
    repo_root: str,
    base_sha: str,
    head_sha: str,
    diff: DiffSummary,
    settings: dict[str, Any],
    hotspots: list[str],
) -> tuple[list[Diagnostic], bool]:
    """Detect refactor-like changes and emit diagnostics."""
    enable = bool(settings.get("enable", True))
    severity = str(settings.get("severity", "info"))
    diagnostics: list[Diagnostic] = []
    if not enable:
        return diagnostics, False

    refactor_like, _rename_ratio, _formatting_only = _refactor_like(
        repo_root, base_sha, head_sha, diff
    )
    if refactor_like:
        diagnostics.append(_refactor_diagnostics(severity))

    if refactor_like and hotspots:
        touched_hotspot = any(_matches(path, hotspots) for path in diff.changed_files)
        if touched_hotspot:
            diagnostics.append(_hotspot_diagnostic(severity))
    return diagnostics, refactor_like
