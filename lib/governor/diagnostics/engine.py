"""Diagnostics collection engine."""

from __future__ import annotations

import dataclasses
from typing import Any

from governor.config import Config
from governor.diagnostics.collectors import (
    collect_architecture,
    collect_complexity,
    collect_duplicate_files,
    collect_duplicate_folders,
    collect_duplicate_functions,
    collect_duplication,
    collect_junk,
    collect_public_api,
    collect_refactor,
    collect_risk,
    collect_ruff,
    collect_suppressions,
    diagnostic_profile,
)
from governor.diagnostics.model import Diagnostic, DiagnosticsSummary, RiskSignals
from governor.diagnostics.snapshot import build_snapshot
from governor.diff import DiffSummary, list_tracked_files
from governor.intent import IntentConfig
from governor.scope import filter_paths


@dataclasses.dataclass(frozen=True)
class DiagnosticsContext:
    """Context for diagnostics collection."""

    repo_root: str
    base_sha: str
    head_sha: str
    diff: DiffSummary
    config: Config
    intent: IntentConfig


def _summary(diagnostics: list[Diagnostic]) -> DiagnosticsSummary:
    """Summarize diagnostics by severity."""
    errors = sum(1 for diag in diagnostics if diag.severity == "error")
    warnings = sum(1 for diag in diagnostics if diag.severity == "warn")
    infos = sum(1 for diag in diagnostics if diag.severity == "info")
    return DiagnosticsSummary(errors=errors, warnings=warnings, infos=infos)


_SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}


def sort_diagnostics(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    """Return diagnostics sorted by severity, category, file, line, code."""

    def key(diag: Diagnostic) -> tuple:
        severity_rank = _SEVERITY_ORDER.get(diag.severity, 3)
        category = diag.category or ""
        if diag.location:
            path = diag.location.path
            line = diag.location.line or 0
            column = diag.location.column or 0
        else:
            path = ""
            line = 0
            column = 0
        return (severity_rank, category, path, line, column, diag.code, diag.message)

    return sorted(diagnostics, key=key)


def limit_diagnostics(
    diagnostics: list[Diagnostic],
    profile: dict[str, Any],
) -> tuple[list[Diagnostic], bool]:
    """Limit diagnostics per category for display output."""
    limits = profile.get("limits", {})
    per_category = int(limits.get("per_category", 0) or 0)
    if per_category <= 0:
        return diagnostics, False
    counts: dict[str, int] = {}
    limited: list[Diagnostic] = []
    truncated = False
    for diag in diagnostics:
        category = diag.category or "uncategorized"
        count = counts.get(category, 0)
        if count < per_category:
            limited.append(diag)
        else:
            truncated = True
        counts[category] = count + 1
    return limited, truncated


def _filter_new_only(head: list[Diagnostic], base: list[Diagnostic]) -> list[Diagnostic]:
    """Filter diagnostics to those not present in baseline."""
    base_keys = {diag.key() for diag in base}
    return [diag for diag in head if diag.key() not in base_keys]


def collect_diagnostics(
    context: DiagnosticsContext,
) -> tuple[list[Diagnostic], DiagnosticsSummary, RiskSignals, bool]:
    """Collect diagnostics, optionally filtering to new-only."""
    profile = diagnostic_profile(context)
    changed_files = context.diff.changed_files
    scope_changed_only = bool(profile.get("diff_scope", {}).get("changed_files_only", True))
    files = [path for path in changed_files if path.endswith(".py")]
    if not scope_changed_only:
        files = list_tracked_files(context.repo_root, ".py")

    scope_files = filter_paths(
        list_tracked_files(context.repo_root),
        context.intent.scope_include,
        context.intent.scope_exclude,
    )

    head_snapshot = build_snapshot(context.repo_root, None, files)
    base_snapshot = build_snapshot(context.repo_root, context.base_sha, files)
    base_all_snapshot = build_snapshot(
        context.repo_root,
        context.base_sha,
        list_tracked_files(context.repo_root, ".py"),
    )
    head_scope_snapshot = build_snapshot(context.repo_root, None, scope_files)
    base_scope_snapshot = build_snapshot(context.repo_root, context.base_sha, scope_files)

    head_ruff = collect_ruff(context, head_snapshot)
    base_ruff = collect_ruff(context, base_snapshot) if profile.get("new_only", True) else []

    head_diags: list[Diagnostic] = []
    base_diags: list[Diagnostic] = []

    head_diags.extend(head_ruff)
    base_diags.extend(base_ruff)

    head_diags.extend(collect_complexity(context, head_snapshot))
    base_diags.extend(
        collect_complexity(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(collect_architecture(context, head_snapshot))
    base_diags.extend(
        collect_architecture(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(collect_public_api(context, head_snapshot))
    base_diags.extend(
        collect_public_api(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(collect_junk(context, head_snapshot))
    base_diags.extend(collect_junk(context, base_snapshot) if profile.get("new_only", True) else [])

    head_diags.extend(collect_duplication(context, head_snapshot, base_all_snapshot))
    head_diags.extend(collect_duplicate_functions(context, head_snapshot, base_snapshot))
    head_diags.extend(collect_duplicate_files(context, head_scope_snapshot, base_scope_snapshot))
    head_diags.extend(collect_duplicate_folders(context, head_scope_snapshot, base_scope_snapshot))

    head_diags.extend(collect_suppressions(context, head_snapshot, head_ruff))
    base_diags.extend(
        collect_suppressions(context, base_snapshot, base_ruff)
        if profile.get("new_only", True)
        else []
    )

    risk_diags, risk_signals = collect_risk(context)
    head_diags.extend(risk_diags)

    refactor_diags, refactor_like = collect_refactor(context)
    head_diags.extend(refactor_diags)

    if profile.get("new_only", True):
        head_diags = _filter_new_only(head_diags, base_diags)

    head_diags = sort_diagnostics(head_diags)
    return head_diags, _summary(head_diags), risk_signals, refactor_like


def diagnostics_fatal(
    diagnostics: list[Diagnostic], intent: IntentConfig, profile: dict[str, Any]
) -> bool:
    """Return True when diagnostics should fail the run."""
    fatal_severity = profile.get("fatal_severity", "none")
    fatal_categories = set(intent.diagnostics_fatal.get("categories", []))
    fatal_codes = set(intent.diagnostics_fatal.get("codes", []))
    for diag in diagnostics:
        if diag.code in fatal_codes:
            return True
        if diag.category in fatal_categories:
            return True
        if fatal_severity != "none" and diag.severity == fatal_severity:
            return True
    return False


def diagnostics_summary_line(summary: DiagnosticsSummary) -> str:
    """Return a compact summary string."""
    return f"{summary.errors} errors, {summary.warnings} warnings, {summary.infos} infos"
