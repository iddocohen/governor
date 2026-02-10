from __future__ import annotations

import math
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation, RiskSignals
from governor.diff import DiffSummary


def _severity_for(value: int | float, warn: int | float, error: int | float) -> str | None:
    if value >= error:
        return "error"
    if value >= warn:
        return "warn"
    return None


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
    dir_spread_warn = int(settings.get("dir_spread_warn", 6))
    dir_spread_error = int(settings.get("dir_spread_error", 12))
    diagnostics: list[Diagnostic] = []
    churn_by_file: dict[str, int] = {}
    for path in sorted(diff.file_stats):
        added, removed = diff.file_stats[path]
        churn = added + removed
        churn_by_file[path] = churn
        file_sev = _severity_for(churn, churn_file_warn, churn_file_error)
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
    files_changed = len(diff.changed_files)
    directories = {
        (path.split("/", 1)[0] if "/" in path else "<root>") for path in diff.changed_files
    }
    dirs_touched = len(directories)
    spread_sev = _severity_for(files_changed, spread_warn, spread_error)
    if spread_sev:
        diagnostics.append(
            Diagnostic(
                code="GOV_CHANGE_SPREAD",
                severity=spread_sev,
                category="risk",
                message=f"Change spans {files_changed} files",
                fix="Consider narrowing the change scope if possible.",
                location=None,
                evidence=["spread"],
            )
        )
    dir_sev = _severity_for(dirs_touched, dir_spread_warn, dir_spread_error)
    if dir_sev:
        diagnostics.append(
            Diagnostic(
                code="GOV_DIR_SPREAD",
                severity=dir_sev,
                category="risk",
                message=f"Changes span {dirs_touched} directories",
                fix="Consider reducing directory spread or splitting the change.",
                location=None,
                evidence=["spread"],
            )
        )
    entropy = _entropy(list(churn_by_file.values()))
    entropy_sev = _severity_for(entropy, entropy_warn, entropy_error)
    if entropy_sev:
        diagnostics.append(
            Diagnostic(
                code="GOV_CHURN_ENTROPY",
                severity=entropy_sev,
                category="risk",
                message=f"High churn entropy ({entropy:.2f})",
                fix="High distribution of changes increases risk; consider grouping changes.",
                location=None,
                evidence=["entropy"],
            )
        )

    signals = RiskSignals(
        total_changed_lines=diff.total_lines,
        files_changed=files_changed,
        entropy=entropy,
        churn_by_file=churn_by_file,
        dirs_touched=dirs_touched,
    )
    return diagnostics, signals
