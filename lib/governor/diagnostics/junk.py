"""Diagnostics for junk markers in added lines."""

from __future__ import annotations

import ast
import re
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation, severity_from_setting
from governor.diff import DiffSummary

TODO_MARKERS = ("TODO", "FIXME", "XXX")
COMMENTED_CODE_RE = re.compile(
    r"^(def|class|import|from|if|for|while|return|raise|with|try|except|elif|else|assert)\b"
)


def _line_has_marker(line: str) -> str | None:
    upper = line.upper()
    for marker in TODO_MARKERS:
        if marker in upper:
            return marker
    return None


def _iter_added_lines(content: str, added_lines: set[int]) -> list[tuple[int, str]]:
    lines = content.splitlines()
    return [
        (line_no, lines[line_no - 1])
        for line_no in sorted(added_lines)
        if 1 <= line_no <= len(lines)
    ]


def _todo_marker(line: str) -> str | None:
    if "#" not in line:
        return None
    _, comment = line.split("#", 1)
    return _line_has_marker(comment)


def _todo_diagnostic(path: str, line_no: int, line: str, severity: str | None) -> list[Diagnostic]:
    marker = _todo_marker(line)
    if not marker or not severity:
        return []
    return [
        Diagnostic(
            code="GOV_JUNK_TODO",
            severity=severity,
            category="maintainability",
            message=f"New marker {marker} introduced",
            fix="Resolve the TODO/FIXME or move it to a tracked issue.",
            location=DiagnosticLocation(path=path, line=line_no, column=1),
            evidence=["junk_marker"],
        )
    ]


def _debug_diagnostic(path: str, line_no: int, line: str, severity: str | None) -> list[Diagnostic]:
    if not severity:
        return []
    stripped = line.lstrip()
    if not (
        stripped.startswith("print(")
        or stripped.startswith("pprint(")
        or stripped.startswith("breakpoint(")
    ):
        return []
    return [
        Diagnostic(
            code="GOV_JUNK_DEBUG",
            severity=severity,
            category="maintainability",
            message="Debug print/breakpoint introduced",
            fix="Remove debug-only statements before merging.",
            location=DiagnosticLocation(path=path, line=line_no, column=1),
            evidence=["junk_marker"],
        )
    ]


def _commented_code_diagnostic(
    path: str, line_no: int, line: str, severity: str | None
) -> list[Diagnostic]:
    if not severity:
        return []
    stripped = line.lstrip()
    if not stripped.startswith("#"):
        return []
    content_line = stripped.lstrip("#").strip()
    if not content_line or not COMMENTED_CODE_RE.match(content_line):
        return []
    return [
        Diagnostic(
            code="GOV_JUNK_COMMENTED",
            severity=severity,
            category="maintainability",
            message="Commented-out code introduced",
            fix="Remove commented-out code or restore it properly.",
            location=DiagnosticLocation(path=path, line=line_no, column=1),
            evidence=["junk_marker"],
        )
    ]


def _has_log_or_raise(node: ast.ExceptHandler) -> bool:
    for child in ast.walk(node):
        if isinstance(child, ast.Raise):
            return True
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Attribute):
                name = func.attr
                if name in {"exception", "error", "warning", "critical"}:
                    return True
            if isinstance(func, ast.Name) and func.id in {"print", "logging"}:
                return True
    return False


def _is_broad_exception(node: ast.ExceptHandler) -> bool:
    if node.type is None:
        return True
    if isinstance(node.type, ast.Name) and node.type.id in {"Exception", "BaseException"}:
        return True
    return False


def _broad_exception_diagnostics(
    path: str, content: str, added: set[int], severity: str | None
) -> list[Diagnostic]:
    if not severity:
        return []
    try:
        tree = ast.parse(content, filename=path)
    except SyntaxError:
        return []
    return [
        Diagnostic(
            code="GOV_JUNK_BROAD_EXCEPT",
            severity=severity,
            category="risk",
            message="Broad exception handler without logging/raise introduced",
            fix="Catch specific exceptions or log/raise within the handler.",
            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
            evidence=["junk_marker"],
        )
        for node in ast.walk(tree)
        if (
            isinstance(node, ast.ExceptHandler)
            and node.lineno in added
            and _is_broad_exception(node)
            and not _has_log_or_raise(node)
        )
    ]


def collect_junk_diagnostics(
    snapshot: dict[str, str], diff: DiffSummary, settings: dict[str, Any]
) -> list[Diagnostic]:
    """Collect diagnostics for junk markers in added lines."""
    todo_sev = severity_from_setting(settings.get("todo", "warn"))
    debug_sev = severity_from_setting(settings.get("debug_print", "warn"))
    comment_sev = severity_from_setting(settings.get("commented_code", "warn"))
    broad_sev = severity_from_setting(settings.get("broad_exception", "warn"))

    diagnostics: list[Diagnostic] = []

    for path in sorted(snapshot):
        content = snapshot[path]
        added = diff.added_lines.get(path, set())
        if not added:
            continue
        for line_no, line in _iter_added_lines(content, added):
            diagnostics.extend(_todo_diagnostic(path, line_no, line, todo_sev))
            diagnostics.extend(_debug_diagnostic(path, line_no, line, debug_sev))
            diagnostics.extend(_commented_code_diagnostic(path, line_no, line, comment_sev))
        diagnostics.extend(_broad_exception_diagnostics(path, content, added, broad_sev))
    return diagnostics
