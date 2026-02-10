"""Risk diagnostics derived from churn and spread."""

from __future__ import annotations

import fnmatch
import math
from typing import Any

from governor.diagnostics.model import (
    Diagnostic,
    DiagnosticLocation,
    RiskSignals,
    cap_severity,
    severity_for_threshold,
    severity_from_setting,
)
from governor.diff import DiffSummary


def _entropy(changes: list[int]) -> float:
    total = sum(changes)
    if total == 0:
        return 0.0
    entropy = 0.0
    for count in changes:
        p = count / total
        if p <= 0:
            continue
        entropy -= p * math.log(p, 2)
    return entropy


def _matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def _risk_paths(diff: DiffSummary, settings: dict[str, Any]) -> list[str]:
    include = settings.get("include_patterns") or ["**/*.py"]
    exclude = settings.get("exclude_patterns") or ["tests/**", "docs/**"]
    paths = [path for path in diff.file_stats if _matches(path, include)]
    return [path for path in paths if not _matches(path, exclude)]


def _churn_by_file(diff: DiffSummary, paths: list[str]) -> dict[str, int]:
    churn: dict[str, int] = {}
    for path in sorted(paths):
        added, removed = diff.file_stats[path]
        churn[path] = added + removed
    return churn


def _directories_touched(changed_files: list[str]) -> int:
    directories = {(path.split("/", 1)[0] if "/" in path else "<root>") for path in changed_files}
    return len(directories)


def _churn_diagnostics(
    churn_by_file: dict[str, int],
    warn: int,
    error: int,
    min_share: float,
    severity_cap: str | None,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    total = sum(churn_by_file.values())
    for path, churn in churn_by_file.items():
        if total and (churn / total) < min_share:
            continue
        file_sev = cap_severity(severity_for_threshold(churn, warn, error), severity_cap)
        if file_sev:
            diagnostics.append(
                Diagnostic(
                    code="GOV_CHURN_RISK",
                    severity=file_sev,
                    category="risk",
                    message=f"High churn in {path}: {churn} lines changed",
                    fix="Consider splitting the change or reviewing carefully.",
                    location=DiagnosticLocation(path=path, line=1, column=1),
                    evidence=["churn"],
                )
            )
    return diagnostics


def _spread_diagnostics(
    files_changed: int, warn: int, error: int, severity_cap: str | None
) -> list[Diagnostic]:
    spread_sev = cap_severity(severity_for_threshold(files_changed, warn, error), severity_cap)
    if not spread_sev:
        return []
    return [
        Diagnostic(
            code="GOV_CHANGE_SPREAD",
            severity=spread_sev,
            category="risk",
            message=f"Change spans {files_changed} files",
            fix="Consider narrowing the change scope if possible.",
            location=None,
            evidence=["spread"],
        )
    ]


def _dir_spread_diagnostics(
    dirs_touched: int, warn: int, error: int, severity_cap: str | None
) -> list[Diagnostic]:
    dir_sev = cap_severity(severity_for_threshold(dirs_touched, warn, error), severity_cap)
    if not dir_sev:
        return []
    return [
        Diagnostic(
            code="GOV_DIR_SPREAD",
            severity=dir_sev,
            category="risk",
            message=f"Changes span {dirs_touched} directories",
            fix="Consider reducing directory spread or splitting the change.",
            location=None,
            evidence=["spread"],
        )
    ]


def _entropy_diagnostics(
    entropy: float, warn: float, error: float, severity_cap: str | None
) -> list[Diagnostic]:
    entropy_sev = cap_severity(severity_for_threshold(entropy, warn, error), severity_cap)
    if not entropy_sev:
        return []
    return [
        Diagnostic(
            code="GOV_CHURN_ENTROPY",
            severity=entropy_sev,
            category="risk",
            message=f"High churn entropy ({entropy:.2f})",
            fix="High distribution of changes increases risk; consider grouping changes.",
            location=None,
            evidence=["entropy"],
        )
    ]


def collect_risk_diagnostics(
    diff: DiffSummary, settings: dict[str, Any]
) -> tuple[list[Diagnostic], RiskSignals]:
    """Collect risk diagnostics from diff churn and entropy."""
    churn_file_warn = int(settings.get("churn_file_warn", 200))
    churn_file_error = int(settings.get("churn_file_error", 400))
    spread_warn = int(settings.get("spread_warn", 15))
    spread_error = int(settings.get("spread_error", 30))
    entropy_warn = float(settings.get("entropy_warn", 1.3))
    entropy_error = float(settings.get("entropy_error", 2.2))
    entropy_min_churn = int(settings.get("entropy_min_churn", 25))
    entropy_min_files = int(settings.get("entropy_min_files", 7))
    churn_min_share = float(settings.get("churn_min_share", 0.5))
    dir_spread_warn = int(settings.get("dir_spread_warn", 6))
    dir_spread_error = int(settings.get("dir_spread_error", 12))
    severity_cap = severity_from_setting(settings.get("severity", "warn"))
    paths = _risk_paths(diff, settings)
    churn_by_file = _churn_by_file(diff, paths)
    files_changed = len(paths)
    dirs_touched = _directories_touched(paths)
    entropy_values = [churn for churn in churn_by_file.values() if churn >= entropy_min_churn]
    entropy = _entropy(entropy_values) if len(entropy_values) >= entropy_min_files else 0.0
    diagnostics: list[Diagnostic] = []
    if severity_cap is not None:
        diagnostics.extend(
            _churn_diagnostics(
                churn_by_file,
                churn_file_warn,
                churn_file_error,
                churn_min_share,
                severity_cap,
            )
        )
        diagnostics.extend(
            _spread_diagnostics(files_changed, spread_warn, spread_error, severity_cap)
        )
        diagnostics.extend(
            _dir_spread_diagnostics(dirs_touched, dir_spread_warn, dir_spread_error, severity_cap)
        )
        diagnostics.extend(_entropy_diagnostics(entropy, entropy_warn, entropy_error, severity_cap))
    signals = RiskSignals(
        total_changed_lines=sum(churn_by_file.values()),
        files_changed=files_changed,
        entropy=entropy,
        churn_by_file=churn_by_file,
        dirs_touched=dirs_touched,
    )
    return diagnostics, signals
