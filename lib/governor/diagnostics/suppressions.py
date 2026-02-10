from __future__ import annotations

from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary


def _severity(value: Any) -> str | None:
    if value is None:
        return None
    severity = str(value)
    if severity == "off":
        return None
    return severity


def _justified(line: str, token: str) -> bool:
    return token in line


def _suppression_markers(line: str) -> list[str]:
    lowered = line.lower()
    markers: set[str] = set()
    if "noqa" in lowered:
        markers.add("noqa")
    if "type: ignore" in lowered or "type:ignore" in lowered:
        markers.add("type: ignore")
    if "ruff: noqa" in lowered:
        markers.add("ruff: noqa")
    if "pylint: disable" in lowered:
        markers.add("pylint: disable")
    if "fmt: off" in lowered or "fmt:off" in lowered:
        markers.add("fmt: off")
    return sorted(markers)


def _ruff_diagnostics_by_line(
    ruff_diagnostics: list[Diagnostic],
) -> dict[tuple[str, int], list[Diagnostic]]:
    mapping: dict[tuple[str, int], list[Diagnostic]] = {}
    for diag in ruff_diagnostics:
        if not diag.location:
            continue
        key = (diag.location.path, diag.location.line or 0)
        mapping.setdefault(key, []).append(diag)
    return mapping


def _line_suppression_diagnostics(
    path: str,
    lines: list[str],
    added: set[int],
    severity: str,
    require_justification: bool,
    token: str,
    ruff_by_line: dict[tuple[str, int], list[Diagnostic]],
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        markers = _suppression_markers(line)
        if "noqa" in markers:
            if require_justification and not _justified(line, token):
                diagnostics.append(
                    Diagnostic(
                        code="GOV_SUPPRESSION_NEW",
                        severity=severity,
                        category="suppressions",
                        message="New noqa added without justification",
                        fix=f"Add a justification comment using '{token}'.",
                        location=DiagnosticLocation(path=path, line=line_no, column=1),
                        evidence=["suppression"],
                    )
                )
            if (path, line_no) not in ruff_by_line:
                diagnostics.append(
                    Diagnostic(
                        code="GOV_SUPPRESSION_USELESS",
                        severity=severity,
                        category="suppressions",
                        message="Noqa suppression added but no diagnostic found on this line",
                        fix="Remove the suppression or explain why it is needed.",
                        location=DiagnosticLocation(path=path, line=line_no, column=1),
                        evidence=["suppression"],
                    )
                )
            markers = [marker for marker in markers if marker != "noqa"]
        for marker in markers:
            if require_justification and not _justified(line, token):
                diagnostics.append(
                    Diagnostic(
                        code="GOV_SUPPRESSION_NEW",
                        severity=severity,
                        category="suppressions",
                        message=f"New suppression '{marker}' added without justification",
                        fix=f"Add a justification comment using '{token}'.",
                        location=DiagnosticLocation(path=path, line=line_no, column=1),
                        evidence=["suppression"],
                    )
                )
    return diagnostics


def _config_suppression_diagnostics(
    path: str,
    lines: list[str],
    added: set[int],
    severity: str,
    require_justification: bool,
    token: str,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        lowered = line.replace(" ", "").lower()
        if "ignore" in lowered or "per-file-ignores" in lowered:
            if require_justification and not _justified(line, token):
                diagnostics.append(
                    Diagnostic(
                        code="GOV_SUPPRESSION_CONFIG",
                        severity=severity,
                        category="suppressions",
                        message="New Ruff ignore configuration without justification",
                        fix=f"Document the reason in-line using '{token}'.",
                        location=DiagnosticLocation(path=path, line=line_no, column=1),
                        evidence=["suppression"],
                    )
                )
    return diagnostics


def collect_suppression_diagnostics(
    snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
    ruff_diagnostics: list[Diagnostic],
) -> list[Diagnostic]:
    """Detect new suppression markers and ruff ignore config changes."""
    severity = _severity(settings.get("severity", "warn"))
    require_justification = bool(settings.get("require_justification", True))
    token = str(settings.get("justification_token", "justification:"))

    if not severity:
        return []

    diagnostics: list[Diagnostic] = []
    ruff_by_line = _ruff_diagnostics_by_line(ruff_diagnostics)

    for path in sorted(snapshot):
        content = snapshot[path]
        added = diff.added_lines.get(path, set())
        if not added:
            continue
        lines = content.splitlines()
        diagnostics.extend(
            _line_suppression_diagnostics(
                path,
                lines,
                added,
                severity,
                require_justification,
                token,
                ruff_by_line,
            )
        )

    for path in sorted(snapshot):
        content = snapshot[path]
        if not path.endswith("pyproject.toml") and not path.endswith("ruff.toml"):
            continue
        added = diff.added_lines.get(path, set())
        if not added:
            continue
        lines = content.splitlines()
        diagnostics.extend(
            _config_suppression_diagnostics(
                path,
                lines,
                added,
                severity,
                require_justification,
                token,
            )
        )
    return diagnostics
