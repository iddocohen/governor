"""YAML-driven diagnostics orchestration for Governor v2."""

from __future__ import annotations

import dataclasses
from dataclasses import asdict
from typing import Any

from governor.diagnostics.architecture import collect_architecture_diagnostics
from governor.diagnostics.complexity import collect_complexity_diagnostics
from governor.diagnostics.duplication import (
    collect_duplicate_file_diagnostics,
    collect_duplication_diagnostics,
)
from governor.diagnostics.duplication_folders import collect_duplicate_folder_diagnostics
from governor.diagnostics.duplication_functions import collect_duplicate_function_diagnostics
from governor.diagnostics.junk import collect_junk_diagnostics
from governor.diagnostics.model import Diagnostic, DiagnosticsSummary, RiskSignals
from governor.diagnostics.public_api import collect_public_api_diagnostics
from governor.diagnostics.refactor import collect_refactor_diagnostics
from governor.diagnostics.ruff import collect_ruff_diagnostics
from governor.diagnostics.snapshot import build_snapshot
from governor.diagnostics.suppressions import collect_suppression_diagnostics
from governor.diff import DiffSummary, list_tracked_files
from governor.scope import filter_paths
from governor.v2.module import ModuleDefinition, default_python_diagnostics_profiles

_SEVERITY_ORDER = {"error": 0, "warn": 1, "info": 2}


@dataclasses.dataclass(frozen=True)
class DiagnosticsBundle:
    """Collected diagnostics and derived metadata."""

    diagnostics: list[Diagnostic]
    display_diagnostics: list[Diagnostic]
    summary: DiagnosticsSummary
    risk_signals: RiskSignals
    refactor_like: bool


def _summary(diagnostics: list[Diagnostic]) -> DiagnosticsSummary:
    return DiagnosticsSummary(
        errors=sum(1 for item in diagnostics if item.severity == "error"),
        warnings=sum(1 for item in diagnostics if item.severity == "warn"),
        infos=sum(1 for item in diagnostics if item.severity == "info"),
    )


def diagnostics_summary_line(summary: DiagnosticsSummary) -> str:
    """Return user-facing diagnostics summary line."""
    return f"{summary.errors} errors, {summary.warnings} warnings, {summary.infos} info"


def _sort_diagnostics(diagnostics: list[Diagnostic]) -> list[Diagnostic]:
    def key(diag: Diagnostic) -> tuple[Any, ...]:
        severity_rank = _SEVERITY_ORDER.get(diag.severity, 3)
        if diag.location:
            path = diag.location.path
            line = diag.location.line or 0
            column = diag.location.column or 0
        else:
            path = ""
            line = 0
            column = 0
        return (severity_rank, diag.category or "", path, line, column, diag.code, diag.message)

    return sorted(diagnostics, key=key)


def _limit_diagnostics(diagnostics: list[Diagnostic], limit: int) -> list[Diagnostic]:
    if limit <= 0:
        return diagnostics
    counts: dict[str, int] = {}
    limited: list[Diagnostic] = []
    for diag in diagnostics:
        category = diag.category or "uncategorized"
        count = counts.get(category, 0)
        if count < limit:
            limited.append(diag)
        counts[category] = count + 1
    return limited


def _filter_new_only(head: list[Diagnostic], base: list[Diagnostic]) -> list[Diagnostic]:
    base_keys = {diag.key() for diag in base}
    return [diag for diag in head if diag.key() not in base_keys]


def _profile(module: ModuleDefinition, profile_name: str) -> dict[str, Any]:
    profiles = module.diagnostics_profiles
    if not profiles and module.module_name == "python":
        profiles = default_python_diagnostics_profiles()
    profile = profiles.get(profile_name)
    if not isinstance(profile, dict):
        raise RuntimeError(
            f"Diagnostics profile '{profile_name}' not found in module '{module.module_name}'"
        )
    return profile


def _scoped_files(
    repo_root: str,
    include: list[str],
    exclude: list[str],
    changed_files: list[str],
    *,
    changed_only: bool,
) -> list[str]:
    files = list(changed_files) if changed_only else list_tracked_files(repo_root)
    return filter_paths(files, include, exclude)


def _scoped_py_files(
    repo_root: str,
    include: list[str],
    exclude: list[str],
    changed_files: list[str],
    *,
    changed_only: bool,
) -> list[str]:
    files = _scoped_files(
        repo_root,
        include,
        exclude,
        changed_files,
        changed_only=changed_only,
    )
    return [path for path in files if path.endswith(".py")]


def _collector_dual(
    collector: str,
    repo_root: str,
    head_snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    profile_data: dict[str, Any],
    *,
    head_ruff: list[Diagnostic] | None = None,
    base_ruff: list[Diagnostic] | None = None,
) -> tuple[list[Diagnostic], list[Diagnostic]]:
    if collector == "ruff":
        head = collect_ruff_diagnostics(
            head_snapshot, repo_root=repo_root, ruff_config=profile_data.get("ruff", {})
        )
        base = collect_ruff_diagnostics(
            base_snapshot, repo_root=repo_root, ruff_config=profile_data.get("ruff", {})
        )
        return head, base
    if collector == "complexity":
        return (
            collect_complexity_diagnostics(head_snapshot, profile_data.get("complexity", {})),
            collect_complexity_diagnostics(base_snapshot, profile_data.get("complexity", {})),
        )
    if collector == "architecture":
        return (
            collect_architecture_diagnostics(
                head_snapshot,
                repo_root=repo_root,
                contract_config=profile_data.get("architecture", {}),
            ),
            collect_architecture_diagnostics(
                base_snapshot,
                repo_root=repo_root,
                contract_config=profile_data.get("architecture", {}),
            ),
        )
    if collector == "public_api":
        return (
            collect_public_api_diagnostics(
                head_snapshot, diff=diff, settings=profile_data.get("public_api", {})
            ),
            collect_public_api_diagnostics(
                base_snapshot, diff=diff, settings=profile_data.get("public_api", {})
            ),
        )
    if collector == "junk":
        return (
            collect_junk_diagnostics(
                head_snapshot, diff=diff, settings=profile_data.get("junk_markers", {})
            ),
            collect_junk_diagnostics(
                base_snapshot, diff=diff, settings=profile_data.get("junk_markers", {})
            ),
        )
    if collector == "suppressions":
        return (
            collect_suppression_diagnostics(
                head_snapshot,
                diff=diff,
                settings=profile_data.get("suppression", {}),
                ruff_diagnostics=head_ruff or [],
            ),
            collect_suppression_diagnostics(
                base_snapshot,
                diff=diff,
                settings=profile_data.get("suppression", {}),
                ruff_diagnostics=base_ruff or [],
            ),
        )
    raise RuntimeError(f"Unsupported dual collector: {collector}")


def _collector_single_with_base(
    collector: str,
    head_snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    profile_data: dict[str, Any],
) -> list[Diagnostic]:
    if collector == "duplication":
        return collect_duplication_diagnostics(
            head_snapshot,
            base_snapshot=base_snapshot,
            diff=diff,
            settings=profile_data.get("duplication", {}),
        )
    if collector == "duplicate_functions":
        return collect_duplicate_function_diagnostics(
            head_snapshot,
            base_snapshot=base_snapshot,
            diff=diff,
            settings=profile_data.get("duplicate_functions", {}),
        )
    if collector == "duplicate_files":
        return collect_duplicate_file_diagnostics(
            head_snapshot,
            base_snapshot=base_snapshot,
            diff=diff,
            settings=profile_data.get("duplicate_files", {}),
        )
    if collector == "duplicate_folders":
        return collect_duplicate_folder_diagnostics(
            head_snapshot,
            base_snapshot=base_snapshot,
            diff=diff,
            settings=profile_data.get("duplicate_folders", {}),
        )
    raise RuntimeError(f"Unsupported single_with_base collector: {collector}")


def _collector_risk(
    diff: DiffSummary, profile_data: dict[str, Any]
) -> tuple[list[Diagnostic], RiskSignals]:
    from governor.diagnostics.risk import collect_risk_diagnostics

    return collect_risk_diagnostics(diff, profile_data.get("risk", {}))


def _collector_refactor(
    repo_root: str,
    base_sha: str,
    head_sha: str,
    diff: DiffSummary,
    profile_data: dict[str, Any],
) -> tuple[list[Diagnostic], bool]:
    return collect_refactor_diagnostics(
        repo_root,
        base_sha,
        head_sha,
        diff,
        profile_data.get("refactor", {}),
        profile_data.get("hotspots", []),
    )


def collect_diagnostics(
    *,
    module: ModuleDefinition,
    repo_root: str,
    diff: DiffSummary,
    base_sha: str,
    head_sha: str,
    include_globs: list[str],
    exclude_globs: list[str],
    diagnostics_profile: str,
    top_n_per_category: int,
) -> DiagnosticsBundle:
    """Collect diagnostics via YAML-defined diagnostic entries."""
    profile_data = _profile(module, diagnostics_profile)
    changed_only = bool((profile_data.get("diff_scope") or {}).get("changed_files_only", True))

    scoped_files = _scoped_files(
        repo_root,
        include_globs,
        exclude_globs,
        diff.changed_files,
        changed_only=changed_only,
    )
    scoped_py = [path for path in scoped_files if path.endswith(".py")]

    all_python_files = _scoped_py_files(
        repo_root,
        include_globs,
        exclude_globs,
        diff.changed_files,
        changed_only=False,
    )

    head_py = build_snapshot(repo_root, None, scoped_py)
    base_py = build_snapshot(repo_root, base_sha or None, scoped_py)
    base_all_py = build_snapshot(repo_root, base_sha or None, all_python_files)
    head_scope = build_snapshot(repo_root, None, scoped_files)
    base_scope = build_snapshot(repo_root, base_sha or None, scoped_files)

    head_diagnostics: list[Diagnostic] = []
    base_diagnostics: list[Diagnostic] = []
    head_ruff: list[Diagnostic] = []
    base_ruff: list[Diagnostic] = []

    risk_signals = RiskSignals(
        total_changed_lines=0,
        files_changed=0,
        entropy=0.0,
        churn_by_file={},
        dirs_touched=0,
    )
    refactor_like = False

    for diagnostic in module.diagnostics:
        if diagnostics_profile not in diagnostic.profiles:
            continue
        if diagnostic.mode == "dual":
            head, base = _collector_dual(
                diagnostic.collector,
                repo_root,
                head_py,
                base_py,
                diff,
                profile_data,
            )
            if diagnostic.collector == "ruff":
                head_ruff = head
                base_ruff = base
            head_diagnostics.extend(head)
            if profile_data.get("new_only", True):
                base_diagnostics.extend(base)
            continue

        if diagnostic.mode == "dual_requires_ruff":
            head, base = _collector_dual(
                diagnostic.collector,
                repo_root,
                head_py,
                base_py,
                diff,
                profile_data,
                head_ruff=head_ruff,
                base_ruff=base_ruff,
            )
            head_diagnostics.extend(head)
            if profile_data.get("new_only", True):
                base_diagnostics.extend(base)
            continue

        if diagnostic.mode == "single_with_base":
            if diagnostic.collector in {"duplicate_folders", "duplicate_files", "duplication"}:
                head_snapshot = head_scope
                base_snapshot = base_scope
            elif diagnostic.collector == "duplicate_functions":
                head_snapshot = head_py
                base_snapshot = base_py
            else:
                head_snapshot = head_py
                base_snapshot = base_all_py
            head_diagnostics.extend(
                _collector_single_with_base(
                    diagnostic.collector,
                    head_snapshot,
                    base_snapshot,
                    diff,
                    profile_data,
                )
            )
            continue

        if diagnostic.mode == "risk":
            risk_diags, risk_signals = _collector_risk(diff, profile_data)
            head_diagnostics.extend(risk_diags)
            continue

        if diagnostic.mode == "refactor":
            refactor_diags, refactor_like = _collector_refactor(
                repo_root,
                base_sha,
                head_sha,
                diff,
                profile_data,
            )
            head_diagnostics.extend(refactor_diags)
            continue

        raise RuntimeError(f"Unsupported diagnostics mode: {diagnostic.mode}")

    if profile_data.get("new_only", True):
        head_diagnostics = _filter_new_only(head_diagnostics, base_diagnostics)

    diagnostics = _sort_diagnostics(head_diagnostics)
    display = _limit_diagnostics(diagnostics, top_n_per_category)
    summary = _summary(diagnostics)

    return DiagnosticsBundle(
        diagnostics=diagnostics,
        display_diagnostics=display,
        summary=summary,
        risk_signals=risk_signals,
        refactor_like=refactor_like,
    )


def diagnostics_fatal(
    diagnostics: list[Diagnostic],
    *,
    module: ModuleDefinition,
    diagnostics_profile: str,
    fatal_categories: list[str] | None = None,
    fatal_codes: list[str] | None = None,
) -> bool:
    """Return True when diagnostics should fail based on module profile + config policy."""
    profile_data = _profile(module, diagnostics_profile)
    fatal_severity = str(profile_data.get("fatal_severity", "none"))
    categories = {str(item) for item in (fatal_categories or [])}
    codes = {str(item) for item in (fatal_codes or [])}

    for diag in diagnostics:
        if diag.code in codes:
            return True
        if diag.category in categories:
            return True
        if fatal_severity != "none" and diag.severity == fatal_severity:
            return True
    return False


def diagnostics_to_json(diagnostics: list[Diagnostic]) -> list[dict[str, Any]]:
    """Convert diagnostics dataclasses to JSON-serializable dicts."""
    payload: list[dict[str, Any]] = []
    for diag in diagnostics:
        item = {
            "code": diag.code,
            "severity": diag.severity,
            "category": diag.category,
            "message": diag.message,
            "fix": diag.fix,
            "location": asdict(diag.location) if diag.location else None,
            "evidence": list(diag.evidence),
        }
        payload.append(item)
    return payload
