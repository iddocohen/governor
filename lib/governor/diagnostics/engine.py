from __future__ import annotations

import dataclasses
import os
from typing import Any

from governor.config import Config
from governor.diagnostics.model import Diagnostic, DiagnosticsSummary, RiskSignals
from governor.diff import DiffSummary, list_tracked_files, read_file_at_commit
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


def _read_head_file(repo_root: str, path: str) -> str | None:
    """Read a file from the working tree."""
    try:
        with open(os.path.join(repo_root, path), "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _build_snapshot(repo_root: str, sha: str | None, paths: list[str]) -> dict[str, str]:
    """Build a snapshot mapping of file contents."""
    snapshot: dict[str, str] = {}
    for path in paths:
        content = (
            read_file_at_commit(repo_root, sha, path) if sha else _read_head_file(repo_root, path)
        )
        if content is None:
            continue
        snapshot[path] = content
    return snapshot


def _diagnostic_profile(context: DiagnosticsContext) -> dict[str, Any]:
    """Return the diagnostics profile dictionary for the intent."""
    profile = context.config.diagnostics_profiles[context.intent.diagnostics_profile]
    return profile.data


def _collect_ruff(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    from governor.diagnostics.ruff import collect_ruff_diagnostics

    profile = _diagnostic_profile(context)
    return collect_ruff_diagnostics(
        snapshot,
        repo_root=context.repo_root,
        ruff_config=profile.get("ruff", {}),
    )


def _collect_complexity(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    from governor.diagnostics.complexity import collect_complexity_diagnostics

    profile = _diagnostic_profile(context)
    return collect_complexity_diagnostics(snapshot, profile.get("complexity", {}))


def _collect_architecture(
    context: DiagnosticsContext, snapshot: dict[str, str]
) -> list[Diagnostic]:
    from governor.diagnostics.architecture import collect_architecture_diagnostics

    profile = _diagnostic_profile(context)
    return collect_architecture_diagnostics(
        snapshot,
        repo_root=context.repo_root,
        contract_config=profile.get("architecture", {}),
    )


def _collect_public_api(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    from governor.diagnostics.public_api import collect_public_api_diagnostics

    profile = _diagnostic_profile(context)
    return collect_public_api_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("public_api", {}),
    )


def _collect_junk(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    from governor.diagnostics.junk import collect_junk_diagnostics

    profile = _diagnostic_profile(context)
    return collect_junk_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("junk_markers", {}),
    )


def _collect_duplication(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    from governor.diagnostics.duplication import collect_duplication_diagnostics

    profile = _diagnostic_profile(context)
    return collect_duplication_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplication", {}),
    )


def _collect_duplicate_files(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    from governor.diagnostics.duplication import collect_duplicate_file_diagnostics

    profile = _diagnostic_profile(context)
    return collect_duplicate_file_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_files", {}),
    )


def _collect_duplicate_functions(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    from governor.diagnostics.duplication import collect_duplicate_function_diagnostics

    profile = _diagnostic_profile(context)
    return collect_duplicate_function_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_functions", {}),
    )


def _collect_duplicate_folders(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    from governor.diagnostics.duplication import collect_duplicate_folder_diagnostics

    profile = _diagnostic_profile(context)
    return collect_duplicate_folder_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_folders", {}),
    )


def _collect_suppressions(
    context: DiagnosticsContext, snapshot: dict[str, str], ruff_diags: list[Diagnostic]
) -> list[Diagnostic]:
    from governor.diagnostics.suppressions import collect_suppression_diagnostics

    profile = _diagnostic_profile(context)
    return collect_suppression_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("suppression", {}),
        ruff_diagnostics=ruff_diags,
    )


def _collect_risk(context: DiagnosticsContext) -> tuple[list[Diagnostic], RiskSignals]:
    from governor.diagnostics.risk import collect_risk_diagnostics

    profile = _diagnostic_profile(context)
    return collect_risk_diagnostics(context.diff, profile.get("risk", {}))


def _collect_refactor(context: DiagnosticsContext) -> tuple[list[Diagnostic], bool]:
    from governor.diagnostics.refactor import collect_refactor_diagnostics

    profile = _diagnostic_profile(context)
    return collect_refactor_diagnostics(
        context.repo_root,
        context.base_sha,
        context.head_sha,
        context.diff,
        profile.get("refactor", {}),
        profile.get("hotspots", []),
    )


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
    profile = _diagnostic_profile(context)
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

    head_snapshot = _build_snapshot(context.repo_root, None, files)
    base_snapshot = _build_snapshot(context.repo_root, context.base_sha, files)
    base_all_snapshot = _build_snapshot(
        context.repo_root,
        context.base_sha,
        list_tracked_files(context.repo_root, ".py"),
    )
    head_scope_snapshot = _build_snapshot(context.repo_root, None, scope_files)
    base_scope_snapshot = _build_snapshot(context.repo_root, context.base_sha, scope_files)

    head_ruff = _collect_ruff(context, head_snapshot)
    base_ruff = _collect_ruff(context, base_snapshot) if profile.get("new_only", True) else []

    head_diags: list[Diagnostic] = []
    base_diags: list[Diagnostic] = []

    head_diags.extend(head_ruff)
    base_diags.extend(base_ruff)

    head_diags.extend(_collect_complexity(context, head_snapshot))
    base_diags.extend(
        _collect_complexity(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(_collect_architecture(context, head_snapshot))
    base_diags.extend(
        _collect_architecture(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(_collect_public_api(context, head_snapshot))
    base_diags.extend(
        _collect_public_api(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(_collect_junk(context, head_snapshot))
    base_diags.extend(
        _collect_junk(context, base_snapshot) if profile.get("new_only", True) else []
    )

    head_diags.extend(_collect_duplication(context, head_snapshot, base_all_snapshot))
    head_diags.extend(_collect_duplicate_functions(context, head_snapshot, base_snapshot))
    head_diags.extend(_collect_duplicate_files(context, head_scope_snapshot, base_scope_snapshot))
    head_diags.extend(_collect_duplicate_folders(context, head_scope_snapshot, base_scope_snapshot))

    head_diags.extend(_collect_suppressions(context, head_snapshot, head_ruff))
    base_diags.extend(
        _collect_suppressions(context, base_snapshot, base_ruff)
        if profile.get("new_only", True)
        else []
    )

    risk_diags, risk_signals = _collect_risk(context)
    head_diags.extend(risk_diags)

    refactor_diags, refactor_like = _collect_refactor(context)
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
