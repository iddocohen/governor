"""Complexity and size diagnostics."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation, severity_for_threshold

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.While,
    ast.Try,
    ast.With,
    ast.Match,
    ast.AsyncFor,
    ast.AsyncWith,
)


@dataclass
class _Metrics:
    branch_count: int = 0
    bool_ops: int = 0
    max_nesting: int = 0


class _MetricVisitor(ast.NodeVisitor):
    def __init__(self, root: ast.AST) -> None:
        self.root = root
        self.metrics = _Metrics()
        self._depth = 0

    def visit(self, node: ast.AST) -> None:
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node is not self.root:
            return
        super().visit(node)

    def _visit_branch(self, node: ast.AST) -> None:
        self.metrics.branch_count += 1
        self._depth += 1
        self.metrics.max_nesting = max(self.metrics.max_nesting, self._depth)
        self.generic_visit(node)
        self._depth -= 1

    def visit_BoolOp(self, node: ast.BoolOp) -> None:
        self.metrics.bool_ops += max(0, len(node.values) - 1)
        self.generic_visit(node)

    def visit_If(self, node: ast.If) -> None:
        self._visit_branch(node)

    def visit_For(self, node: ast.For) -> None:
        self._visit_branch(node)

    def visit_While(self, node: ast.While) -> None:
        self._visit_branch(node)

    def visit_Try(self, node: ast.Try) -> None:
        self._visit_branch(node)

    def visit_With(self, node: ast.With) -> None:
        self._visit_branch(node)

    def visit_Match(self, node: ast.Match) -> None:
        self._visit_branch(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
        self._visit_branch(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:
        self._visit_branch(node)


def _complexity_for(node: ast.AST) -> _Metrics:
    visitor = _MetricVisitor(node)
    visitor.visit(node)
    return visitor.metrics


def _function_length(node: ast.AST) -> int | None:
    end_line = getattr(node, "end_lineno", None)
    if end_line is None:
        return None
    return end_line - node.lineno + 1


def _file_length_diagnostics(
    path: str,
    content: str,
    file_warn: int,
    file_error: int,
) -> list[Diagnostic]:
    file_len = len(content.splitlines())
    file_sev = severity_for_threshold(file_len, file_warn, file_error)
    if not file_sev:
        return []
    return [
        Diagnostic(
            code="GOV_FILE_LENGTH",
            severity=file_sev,
            category="maintainability",
            message=f"File length {file_len} exceeds {file_warn}/{file_error}",
            fix="Consider splitting the file into smaller modules.",
            location=DiagnosticLocation(path=path, line=1, column=1),
            evidence=["file_length"],
        )
    ]


def _function_diagnostics(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    path: str,
    warn: int,
    error: int,
    fn_warn: int,
    fn_error: int,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    metrics = _complexity_for(node)
    complexity = 1 + metrics.branch_count + metrics.bool_ops
    sev = severity_for_threshold(complexity, warn, error)
    if sev:
        diagnostics.append(
            Diagnostic(
                code="GOV_COMPLEXITY",
                severity=sev,
                category="maintainability",
                message=f"Complexity {complexity} exceeds {warn}/{error} in {node.name}",
                fix="Reduce branching or split the function.",
                location=DiagnosticLocation(path=path, line=node.lineno, column=0),
                evidence=["complexity"],
            )
        )
    length = _function_length(node)
    if length is None:
        return diagnostics
    length_sev = severity_for_threshold(length, fn_warn, fn_error)
    if length_sev:
        diagnostics.append(
            Diagnostic(
                code="GOV_FUNCTION_LENGTH",
                severity=length_sev,
                category="maintainability",
                message=f"Function length {length} exceeds {fn_warn}/{fn_error}",
                fix="Split the function into smaller units.",
                location=DiagnosticLocation(path=path, line=node.lineno, column=0),
                evidence=["function_length"],
            )
        )
    return diagnostics


def _parse_tree(content: str, path: str) -> ast.AST | None:
    try:
        return ast.parse(content, filename=path)
    except SyntaxError:
        return None


def collect_complexity_diagnostics(
    snapshot: dict[str, str], settings: dict[str, Any]
) -> list[Diagnostic]:
    """Collect complexity diagnostics for a snapshot."""
    warn = int(settings.get("warn", 10))
    error = int(settings.get("error", 15))
    fn_warn = int(settings.get("function_length_warn", 60))
    fn_error = int(settings.get("function_length_error", 90))
    file_warn = int(settings.get("file_length_warn", 400))
    file_error = int(settings.get("file_length_error", 800))

    diagnostics: list[Diagnostic] = []

    for path in sorted(snapshot):
        content = snapshot[path]
        if not path.endswith(".py"):
            continue
        diagnostics.extend(_file_length_diagnostics(path, content, file_warn, file_error))
        tree = _parse_tree(content, path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                diagnostics.extend(
                    _function_diagnostics(node, path, warn, error, fn_warn, fn_error)
                )
    return diagnostics
