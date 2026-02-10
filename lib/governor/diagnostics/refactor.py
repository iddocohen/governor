"""Diagnostics for refactor-like change detection."""

from __future__ import annotations

import fnmatch
from typing import Any

from governor.diagnostics.model import Diagnostic
from governor.diff import DiffSummary, list_renames, whitespace_only_change


def _matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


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

    renames = list_renames(repo_root, base_sha, head_sha)
    rename_ratio = 0.0
    if diff.changed_files:
        rename_ratio = len(renames) / max(1, len(diff.changed_files))

    formatting_only = whitespace_only_change(repo_root, base_sha, head_sha)

    refactor_like = formatting_only or rename_ratio >= 0.6
    if refactor_like:
        diagnostics.append(
            Diagnostic(
                code="GOV_REFACTOR_LIKE",
                severity=severity,
                category="maintainability",
                message="Refactor-like change detected; diagnostics may be noisy",
                fix="Review change intent and ensure functional changes are covered by tests.",
                location=None,
                evidence=["refactor"],
            )
        )

    if refactor_like and hotspots:
        touched_hotspot = any(_matches(path, hotspots) for path in diff.changed_files)
        if touched_hotspot:
            diagnostics.append(
                Diagnostic(
                    code="GOV_REFACTOR_HOTSPOT",
                    severity=severity,
                    category="risk",
                    message="Refactor-like change in hotspot area",
                    fix="Consider additional validation or targeted tests.",
                    location=None,
                    evidence=["refactor"],
                )
            )
    return diagnostics, refactor_like
