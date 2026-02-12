"""Diagnostics for public API hygiene."""

from __future__ import annotations

import ast
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation, severity_from_setting
from governor.diff import DiffSummary


def _is_public(name: str) -> bool:
    return not name.startswith("_")


def _missing_type_hints(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    args = node.args
    missing = [
        arg.arg
        for arg in args.posonlyargs + args.args + args.kwonlyargs
        if arg.arg not in {"self", "cls"} and arg.annotation is None
    ]
    missing.extend(
        arg.arg for arg in (args.vararg, args.kwarg) if arg is not None and arg.annotation is None
    )
    if node.returns is None:
        missing.append("return")
    return missing


def _has_tests(diff: DiffSummary) -> bool:
    for path in diff.changed_files:
        if "tests" in path.split("/"):
            return True
        if path.startswith("tests/") or path.endswith("_test.py") or path.startswith("test_"):
            return True
    return False


def _class_docstring_diagnostics(
    node: ast.ClassDef, path: str, severity: str | None
) -> list[Diagnostic]:
    if not severity or ast.get_docstring(node, clean=False):
        return []
    return [
        Diagnostic(
            code="GOV_PUBLIC_DOCSTRING",
            severity=severity,
            category="docs",
            message=f"Public class '{node.name}' missing docstring",
            fix="Add a docstring to the public class.",
            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
            evidence=["public_api"],
        )
    ]


def _function_docstring_diagnostics(
    node: ast.FunctionDef | ast.AsyncFunctionDef, path: str, severity: str | None
) -> list[Diagnostic]:
    if not severity or ast.get_docstring(node, clean=False):
        return []
    return [
        Diagnostic(
            code="GOV_PUBLIC_DOCSTRING",
            severity=severity,
            category="docs",
            message=f"Public function '{node.name}' missing docstring",
            fix="Add a docstring to the public function.",
            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
            evidence=["public_api"],
        )
    ]


def _function_type_hint_diagnostics(
    node: ast.FunctionDef | ast.AsyncFunctionDef, path: str, severity: str | None
) -> list[Diagnostic]:
    if not severity:
        return []
    missing = _missing_type_hints(node)
    if not missing:
        return []
    return [
        Diagnostic(
            code="GOV_PUBLIC_TYPE_HINT",
            severity=severity,
            category="maintainability",
            message=(
                "Public function '{name}' missing type hints: {missing}".format(
                    name=node.name,
                    missing=", ".join(missing),
                )
            ),
            fix="Add type hints for public APIs.",
            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
            evidence=["public_api"],
        )
    ]


def _diagnose_public_nodes(
    tree: ast.Module,
    path: str,
    changed_lines: set[int],
    doc_sev: str | None,
    type_sev: str | None,
) -> tuple[list[Diagnostic], bool]:
    diagnostics: list[Diagnostic] = []
    public_symbols_found = False
    for node in tree.body:
        class_diags, class_found = _public_class_diagnostics(node, path, changed_lines, doc_sev)
        func_diags, func_found = _public_function_diagnostics(
            node, path, changed_lines, doc_sev, type_sev
        )
        if class_found or func_found:
            public_symbols_found = True
        diagnostics.extend(class_diags)
        diagnostics.extend(func_diags)
    return diagnostics, public_symbols_found


def _public_class_diagnostics(
    node: ast.stmt,
    path: str,
    changed_lines: set[int],
    doc_sev: str | None,
) -> tuple[list[Diagnostic], bool]:
    if not isinstance(node, ast.ClassDef):
        return [], False
    if not _is_public(node.name) or node.lineno not in changed_lines:
        return [], False
    return _class_docstring_diagnostics(node, path, doc_sev), True


def _public_function_diagnostics(
    node: ast.stmt,
    path: str,
    changed_lines: set[int],
    doc_sev: str | None,
    type_sev: str | None,
) -> tuple[list[Diagnostic], bool]:
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return [], False
    if not _is_public(node.name) or node.lineno not in changed_lines:
        return [], False
    diagnostics: list[Diagnostic] = []
    diagnostics.extend(_function_docstring_diagnostics(node, path, doc_sev))
    diagnostics.extend(_function_type_hint_diagnostics(node, path, type_sev))
    return diagnostics, True


def collect_public_api_diagnostics(
    snapshot: dict[str, str], diff: DiffSummary, settings: dict[str, Any]
) -> list[Diagnostic]:
    """Collect diagnostics for public API hygiene."""
    doc_sev = severity_from_setting(settings.get("docstring", "warn"))
    type_sev = severity_from_setting(settings.get("type_hints", "warn"))
    test_sev = severity_from_setting(settings.get("require_tests", "warn"))

    diagnostics: list[Diagnostic] = []
    public_symbols_found = False

    for path in sorted(snapshot):
        content = snapshot[path]
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        changed_lines = diff.added_lines.get(path, set())
        file_diags, found = _diagnose_public_nodes(tree, path, changed_lines, doc_sev, type_sev)
        if found:
            public_symbols_found = True
        diagnostics.extend(file_diags)
    if test_sev and public_symbols_found and not _has_tests(diff):
        diagnostics.append(
            Diagnostic(
                code="GOV_PUBLIC_TESTS",
                severity=test_sev,
                category="testing",
                message="New public API without tests in this change.",
                fix="Add tests under tests/ to cover the new public API.",
                location=None,
                evidence=["public_api"],
            )
        )

    return diagnostics
