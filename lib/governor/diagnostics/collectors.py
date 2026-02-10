"""Collector helpers for diagnostics engine."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from governor.diagnostics.model import Diagnostic, RiskSignals

if TYPE_CHECKING:
    from governor.diagnostics.engine import DiagnosticsContext


def diagnostic_profile(context: DiagnosticsContext) -> dict[str, Any]:
    """Return the diagnostics profile dictionary for the intent."""
    profile = context.config.diagnostics_profiles[context.intent.diagnostics_profile]
    return profile.data


def collect_ruff(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    """Collect Ruff diagnostics for a snapshot."""
    from governor.diagnostics.ruff import collect_ruff_diagnostics

    profile = diagnostic_profile(context)
    return collect_ruff_diagnostics(
        snapshot,
        repo_root=context.repo_root,
        ruff_config=profile.get("ruff", {}),
    )


def collect_complexity(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    """Collect complexity diagnostics for a snapshot."""
    from governor.diagnostics.complexity import collect_complexity_diagnostics

    profile = diagnostic_profile(context)
    return collect_complexity_diagnostics(snapshot, profile.get("complexity", {}))


def collect_architecture(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    """Collect architecture diagnostics for a snapshot."""
    from governor.diagnostics.architecture import collect_architecture_diagnostics

    profile = diagnostic_profile(context)
    return collect_architecture_diagnostics(
        snapshot,
        repo_root=context.repo_root,
        contract_config=profile.get("architecture", {}),
    )


def collect_public_api(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    """Collect public API diagnostics for a snapshot."""
    from governor.diagnostics.public_api import collect_public_api_diagnostics

    profile = diagnostic_profile(context)
    return collect_public_api_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("public_api", {}),
    )


def collect_junk(context: DiagnosticsContext, snapshot: dict[str, str]) -> list[Diagnostic]:
    """Collect junk-marker diagnostics for a snapshot."""
    from governor.diagnostics.junk import collect_junk_diagnostics

    profile = diagnostic_profile(context)
    return collect_junk_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("junk_markers", {}),
    )


def collect_duplication(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    """Collect duplicate-block diagnostics."""
    from governor.diagnostics.duplication import collect_duplication_diagnostics

    profile = diagnostic_profile(context)
    return collect_duplication_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplication", {}),
    )


def collect_duplicate_files(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    """Collect duplicate file diagnostics."""
    from governor.diagnostics.duplication import collect_duplicate_file_diagnostics

    profile = diagnostic_profile(context)
    return collect_duplicate_file_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_files", {}),
    )


def collect_duplicate_functions(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    """Collect duplicate function diagnostics."""
    from governor.diagnostics.duplication_functions import collect_duplicate_function_diagnostics

    profile = diagnostic_profile(context)
    return collect_duplicate_function_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_functions", {}),
    )


def collect_duplicate_folders(
    context: DiagnosticsContext, snapshot: dict[str, str], base_snapshot: dict[str, str]
) -> list[Diagnostic]:
    """Collect duplicate folder diagnostics."""
    from governor.diagnostics.duplication_folders import collect_duplicate_folder_diagnostics

    profile = diagnostic_profile(context)
    return collect_duplicate_folder_diagnostics(
        snapshot,
        base_snapshot=base_snapshot,
        diff=context.diff,
        settings=profile.get("duplicate_folders", {}),
    )


def collect_suppressions(
    context: DiagnosticsContext, snapshot: dict[str, str], ruff_diags: list[Diagnostic]
) -> list[Diagnostic]:
    """Collect suppression hygiene diagnostics."""
    from governor.diagnostics.suppressions import collect_suppression_diagnostics

    profile = diagnostic_profile(context)
    return collect_suppression_diagnostics(
        snapshot,
        diff=context.diff,
        settings=profile.get("suppression", {}),
        ruff_diagnostics=ruff_diags,
    )


def collect_risk(context: DiagnosticsContext) -> tuple[list[Diagnostic], RiskSignals]:
    """Collect churn/spread/entropy diagnostics."""
    from governor.diagnostics.risk import collect_risk_diagnostics

    profile = diagnostic_profile(context)
    return collect_risk_diagnostics(context.diff, profile.get("risk", {}))


def collect_refactor(context: DiagnosticsContext) -> tuple[list[Diagnostic], bool]:
    """Collect refactor-like diagnostics."""
    from governor.diagnostics.refactor import collect_refactor_diagnostics

    profile = diagnostic_profile(context)
    return collect_refactor_diagnostics(
        context.repo_root,
        context.base_sha,
        context.head_sha,
        context.diff,
        profile.get("refactor", {}),
        profile.get("hotspots", []),
    )
