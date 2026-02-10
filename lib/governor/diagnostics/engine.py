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


@dataclasses.dataclass(frozen=True)
class SnapshotSet:
    """Snapshots used for diagnostics collection."""

    head: dict[str, str]
    base: dict[str, str]
    base_all: dict[str, str]
    head_scope: dict[str, str]
    base_scope: dict[str, str]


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


def _tracked_python_files(context: DiagnosticsContext, profile: dict[str, Any]) -> list[str]:
    changed_files = context.diff.changed_files
    scope_changed_only = bool(profile.get("diff_scope", {}).get("changed_files_only", True))
    files = [path for path in changed_files if path.endswith(".py")]
    if not scope_changed_only:
        files = list_tracked_files(context.repo_root, ".py")
    return files


def _scope_files(context: DiagnosticsContext) -> list[str]:
    return filter_paths(
        list_tracked_files(context.repo_root),
        context.intent.scope_include,
        context.intent.scope_exclude,
    )


def _build_snapshots(context: DiagnosticsContext, files: list[str]) -> SnapshotSet:
    scope_files = _scope_files(context)
    return SnapshotSet(
        head=build_snapshot(context.repo_root, None, files),
        base=build_snapshot(context.repo_root, context.base_sha, files),
        base_all=build_snapshot(
            context.repo_root,
            context.base_sha,
            list_tracked_files(context.repo_root, ".py"),
        ),
        head_scope=build_snapshot(context.repo_root, None, scope_files),
        base_scope=build_snapshot(context.repo_root, context.base_sha, scope_files),
    )


def _extend_dual(
    context: DiagnosticsContext,
    profile: dict[str, Any],
    head_diags: list[Diagnostic],
    base_diags: list[Diagnostic],
    collector,
    head_snapshot: dict[str, str],
    base_snapshot: dict[str, str],
) -> None:
    head_diags.extend(collector(context, head_snapshot))
    if profile.get("new_only", True):
        base_diags.extend(collector(context, base_snapshot))


def _collect_head_base(
    context: DiagnosticsContext, snapshots: SnapshotSet, profile: dict[str, Any]
) -> tuple[list[Diagnostic], list[Diagnostic], list[Diagnostic], list[Diagnostic]]:
    head_diags: list[Diagnostic] = []
    base_diags: list[Diagnostic] = []

    head_ruff = collect_ruff(context, snapshots.head)
    base_ruff = collect_ruff(context, snapshots.base) if profile.get("new_only", True) else []
    head_diags.extend(head_ruff)
    base_diags.extend(base_ruff)

    _extend_dual(
        context, profile, head_diags, base_diags, collect_complexity, snapshots.head, snapshots.base
    )
    _extend_dual(
        context,
        profile,
        head_diags,
        base_diags,
        collect_architecture,
        snapshots.head,
        snapshots.base,
    )
    _extend_dual(
        context, profile, head_diags, base_diags, collect_public_api, snapshots.head, snapshots.base
    )
    _extend_dual(
        context, profile, head_diags, base_diags, collect_junk, snapshots.head, snapshots.base
    )

    head_diags.extend(collect_duplication(context, snapshots.head, snapshots.base_all))
    head_diags.extend(collect_duplicate_functions(context, snapshots.head, snapshots.base))
    head_diags.extend(collect_duplicate_files(context, snapshots.head_scope, snapshots.base_scope))
    head_diags.extend(
        collect_duplicate_folders(context, snapshots.head_scope, snapshots.base_scope)
    )

    head_diags.extend(collect_suppressions(context, snapshots.head, head_ruff))
    if profile.get("new_only", True):
        base_diags.extend(collect_suppressions(context, snapshots.base, base_ruff))

    return head_diags, base_diags, head_ruff, base_ruff


def collect_diagnostics(
    context: DiagnosticsContext,
) -> tuple[list[Diagnostic], DiagnosticsSummary, RiskSignals, bool]:
    """Collect diagnostics, optionally filtering to new-only."""
    profile = diagnostic_profile(context)
    files = _tracked_python_files(context, profile)
    snapshots = _build_snapshots(context, files)
    head_diags, base_diags, _head_ruff, _base_ruff = _collect_head_base(context, snapshots, profile)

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
