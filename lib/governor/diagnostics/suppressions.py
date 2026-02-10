from __future__ import annotations

import io
import tokenize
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


def _suppression_markers(comment_text: str) -> list[str]:
    lowered = comment_text.lower()
    patterns = {
        "noqa": ("noqa",),
        "type: ignore": ("type: ignore", "type:ignore"),
        "ruff: noqa": ("ruff: noqa",),
        "pylint: disable": ("pylint: disable",),
        "fmt: off": ("fmt: off", "fmt:off"),
    }
    return sorted(
        [name for name, needles in patterns.items() if any(needle in lowered for needle in needles)]
    )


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


def _comment_map(content: str) -> dict[int, list[str]]:
    comments: dict[int, list[str]] = {}
    try:
        tokens = tokenize.generate_tokens(io.StringIO(content).readline)
    except tokenize.TokenError:
        return comments
    for tok in tokens:
        if tok.type == tokenize.COMMENT:
            comments.setdefault(tok.start[0], []).append(tok.string)
    return comments


def _noqa_diagnostics(
    path: str,
    line_no: int,
    comment: str,
    severity: str,
    require_justification: bool,
    token: str,
    ruff_by_line: dict[tuple[str, int], list[Diagnostic]],
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    if require_justification and not _justified(comment, token):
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
    return diagnostics


def _generic_suppression_diagnostics(
    path: str,
    line_no: int,
    comment: str,
    marker: str,
    severity: str,
    require_justification: bool,
    token: str,
) -> list[Diagnostic]:
    if require_justification and not _justified(comment, token):
        return [
            Diagnostic(
                code="GOV_SUPPRESSION_NEW",
                severity=severity,
                category="suppressions",
                message=f"New suppression '{marker}' added without justification",
                fix=f"Add a justification comment using '{token}'.",
                location=DiagnosticLocation(path=path, line=line_no, column=1),
                evidence=["suppression"],
            )
        ]
    return []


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
    comment_map = _comment_map("\n".join(lines))
    for line_no in sorted(added):
        diagnostics.extend(
            _suppression_diagnostics_for_line(
                path,
                line_no,
                comment_map,
                severity,
                require_justification,
                token,
                ruff_by_line,
            )
        )
    return diagnostics


def _suppression_diagnostics_for_line(
    path: str,
    line_no: int,
    comment_map: dict[int, list[str]],
    severity: str,
    require_justification: bool,
    token: str,
    ruff_by_line: dict[tuple[str, int], list[Diagnostic]],
) -> list[Diagnostic]:
    comments = comment_map.get(line_no, [])
    if not comments:
        return []
    comment_text = " ".join(comments)
    markers = _suppression_markers(comment_text)
    if not markers:
        return []
    diagnostics: list[Diagnostic] = []
    if "noqa" in markers:
        diagnostics.extend(
            _noqa_diagnostics(
                path,
                line_no,
                comment_text,
                severity,
                require_justification,
                token,
                ruff_by_line,
            )
        )
    other_markers = [marker for marker in markers if marker != "noqa"]
    for marker in other_markers:
        diagnostics.extend(
            _generic_suppression_diagnostics(
                path,
                line_no,
                comment_text,
                marker,
                severity,
                require_justification,
                token,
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
        if (
            ("ignore" in lowered or "per-file-ignores" in lowered)
            and require_justification
            and not _justified(line, token)
        ):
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


def _scan_line_suppressions(
    snapshot: dict[str, str],
    diff: DiffSummary,
    severity: str,
    require_justification: bool,
    token: str,
    ruff_by_line: dict[tuple[str, int], list[Diagnostic]],
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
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
    return diagnostics


def _scan_config_suppressions(
    snapshot: dict[str, str],
    diff: DiffSummary,
    severity: str,
    require_justification: bool,
    token: str,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for path in sorted(snapshot):
        if not path.endswith("pyproject.toml") and not path.endswith("ruff.toml"):
            continue
        content = snapshot[path]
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

    ruff_by_line = _ruff_diagnostics_by_line(ruff_diagnostics)
    diagnostics: list[Diagnostic] = []
    diagnostics.extend(
        _scan_line_suppressions(
            snapshot,
            diff,
            severity,
            require_justification,
            token,
            ruff_by_line,
        )
    )
    diagnostics.extend(
        _scan_config_suppressions(
            snapshot,
            diff,
            severity,
            require_justification,
            token,
        )
    )
    return diagnostics
