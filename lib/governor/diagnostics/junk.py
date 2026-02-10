from __future__ import annotations

import ast
import re
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary

TODO_MARKERS = ("TODO", "FIXME", "XXX")
COMMENTED_CODE_RE = re.compile(
    r"^(def|class|import|from|if|for|while|return|raise|with|try|except|elif|else|assert)\b"
)


def _severity(value: Any) -> str | None:
    if value is None:
        return None
    severity = str(value)
    if severity == "off":
        return None
    return severity


def _line_has_marker(line: str) -> str | None:
    upper = line.upper()
    for marker in TODO_MARKERS:
        if marker in upper:
            return marker
    return None


def _iter_added_lines(content: str, added_lines: set[int]) -> list[tuple[int, str]]:
    lines = content.splitlines()
    results: list[tuple[int, str]] = []
    for line_no in sorted(added_lines):
        if 1 <= line_no <= len(lines):
            results.append((line_no, lines[line_no - 1]))
    return results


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


def collect_junk_diagnostics(
    snapshot: dict[str, str], diff: DiffSummary, settings: dict[str, Any]
) -> list[Diagnostic]:
    """Collect diagnostics for junk markers in added lines."""
    todo_sev = _severity(settings.get("todo", "warn"))
    debug_sev = _severity(settings.get("debug_print", "warn"))
    comment_sev = _severity(settings.get("commented_code", "warn"))
    broad_sev = _severity(settings.get("broad_exception", "warn"))

    diagnostics: list[Diagnostic] = []

    for path in sorted(snapshot):
        content = snapshot[path]
        added = diff.added_lines.get(path, set())
        if not added:
            continue
        for line_no, line in _iter_added_lines(content, added):
            marker = _line_has_marker(line)
            if marker and todo_sev:
                diagnostics.append(
                    Diagnostic(
                        code="GOV_JUNK_TODO",
                        severity=todo_sev,
                        category="maintainability",
                        message=f"New marker {marker} introduced",
                        fix="Resolve the TODO/FIXME or move it to a tracked issue.",
                        location=DiagnosticLocation(path=path, line=line_no, column=1),
                        evidence=["junk_marker"],
                    )
                )
            if debug_sev:
                stripped = line.lstrip()
                if (
                    stripped.startswith("print(")
                    or stripped.startswith("pprint(")
                    or stripped.startswith("breakpoint(")
                ):
                    diagnostics.append(
                        Diagnostic(
                            code="GOV_JUNK_DEBUG",
                            severity=debug_sev,
                            category="maintainability",
                            message="Debug print/breakpoint introduced",
                            fix="Remove debug-only statements before merging.",
                            location=DiagnosticLocation(path=path, line=line_no, column=1),
                            evidence=["junk_marker"],
                        )
                    )
            if comment_sev:
                stripped = line.lstrip()
                if stripped.startswith("#"):
                    content_line = stripped.lstrip("#").strip()
                    if content_line and COMMENTED_CODE_RE.match(content_line):
                        diagnostics.append(
                            Diagnostic(
                                code="GOV_JUNK_COMMENTED",
                                severity=comment_sev,
                                category="maintainability",
                                message="Commented-out code introduced",
                                fix="Remove commented-out code or restore it properly.",
                                location=DiagnosticLocation(path=path, line=line_no, column=1),
                                evidence=["junk_marker"],
                            )
                        )
        if broad_sev:
            try:
                tree = ast.parse(content, filename=path)
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.ExceptHandler) and node.lineno in added:
                    if _is_broad_exception(node) and not _has_log_or_raise(node):
                        diagnostics.append(
                            Diagnostic(
                                code="GOV_JUNK_BROAD_EXCEPT",
                                severity=broad_sev,
                                category="risk",
                                message="Broad exception handler without logging/raise introduced",
                                fix="Catch specific exceptions or log/raise within the handler.",
                                location=DiagnosticLocation(path=path, line=node.lineno, column=0),
                                evidence=["junk_marker"],
                            )
                        )
    return diagnostics
