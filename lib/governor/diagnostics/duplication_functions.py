"""Duplicate function diagnostics."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import Any

from governor.diagnostics.duplication_utils import hash_text
from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary


@dataclass(frozen=True)
class _FunctionInfo:
    fingerprint: str
    path: str
    qualname: str
    lineno: int
    end_lineno: int
    touched: bool


class _FunctionVisitor(ast.NodeVisitor):
    def __init__(self, path: str, changed: set[int], minimum: int) -> None:
        self.path = path
        self.changed_lines = changed
        self.min_lines = minimum
        self.stack: list[str] = []
        self.found: list[_FunctionInfo] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._handle(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._handle(node)

    def _handle(self, node: ast.AST) -> None:
        end_line = getattr(node, "end_lineno", None)
        if end_line is None:
            return
        length = end_line - node.lineno + 1
        if length < self.min_lines:
            return
        body_nodes = list(getattr(node, "body", []))
        if body_nodes and isinstance(body_nodes[0], ast.Expr):
            value = getattr(body_nodes[0], "value", None)
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                body_nodes = body_nodes[1:]
        body_dump = ast.dump(
            ast.Module(body=body_nodes, type_ignores=[]),
            include_attributes=False,
        )
        fingerprint = hash_text(body_dump)
        qualname = ".".join([*self.stack, getattr(node, "name", "<fn>")])
        touched = _touched(node.lineno, end_line, self.changed_lines)
        self.found.append(
            _FunctionInfo(
                fingerprint=fingerprint,
                path=self.path,
                qualname=qualname,
                lineno=getattr(node, "lineno", 1),
                end_lineno=end_line,
                touched=touched,
            )
        )


def _touched(start: int, end: int, changed_lines: set[int]) -> bool:
    return any(start <= line_no <= end for line_no in changed_lines)


def _function_fingerprints(
    snapshot: dict[str, str], diff: DiffSummary, min_lines: int
) -> list[_FunctionInfo]:
    functions: list[_FunctionInfo] = []
    for path in sorted(snapshot):
        content = snapshot[path]
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        visitor = _FunctionVisitor(path, diff.added_lines.get(path, set()), min_lines)
        visitor.visit(tree)
        functions.extend(visitor.found)
    return functions


def _function_map(functions: list[_FunctionInfo]) -> dict[str, list[_FunctionInfo]]:
    mapping: dict[str, list[_FunctionInfo]] = {}
    for fn in functions:
        mapping.setdefault(fn.fingerprint, []).append(fn)
    return mapping


def _duplicate_candidates(
    head_map: dict[str, list[_FunctionInfo]],
    base_map: dict[str, list[_FunctionInfo]],
) -> list[tuple[_FunctionInfo, _FunctionInfo]]:
    duplicates: list[tuple[_FunctionInfo, _FunctionInfo]] = []
    for fingerprint, funcs in sorted(head_map.items()):
        if len(funcs) < 2:
            continue
        base_funcs = base_map.get(fingerprint, [])
        if len(base_funcs) >= 2:
            base_keys = {(fn.path, fn.qualname) for fn in base_funcs}
            head_keys = {(fn.path, fn.qualname) for fn in funcs}
            if head_keys.issubset(base_keys):
                continue
        if not any(fn.touched for fn in funcs):
            continue
        primary = next(fn for fn in funcs if fn.touched)
        other = next(fn for fn in funcs if fn is not primary)
        duplicates.append((primary, other))
    return duplicates


def collect_duplicate_function_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate function bodies introduced in the diff."""
    min_lines = int(settings.get("min_lines", 4))
    severity = str(settings.get("severity", "warn"))

    head_map = _function_map(_function_fingerprints(snapshot, diff, min_lines))
    base_map = _function_map(_function_fingerprints(base_snapshot, diff, min_lines))

    diagnostics: list[Diagnostic] = []
    for primary, other in _duplicate_candidates(head_map, base_map):
        diagnostics.append(
            Diagnostic(
                code="GOV_DUPLICATE_FUNCTION",
                severity=severity,
                category="maintainability",
                message=(
                    f"Duplicate function body: {primary.qualname} matches "
                    f"{other.qualname} in {other.path}"
                ),
                fix="Extract shared logic into a helper to avoid duplication.",
                location=DiagnosticLocation(path=primary.path, line=primary.lineno, column=1),
                evidence=["duplicate_function"],
            )
        )
    return diagnostics
