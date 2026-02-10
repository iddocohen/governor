from __future__ import annotations

import ast
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary


def _is_public(name: str) -> bool:
    return not name.startswith("_")


def _missing_type_hints(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    missing: list[str] = []
    args = node.args
    for arg in args.posonlyargs + args.args + args.kwonlyargs:
        if arg.arg in {"self", "cls"}:
            continue
        if arg.annotation is None:
            missing.append(arg.arg)
    for arg in [args.vararg, args.kwarg]:
        if arg is not None and arg.annotation is None:
            missing.append(arg.arg)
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


def _severity(value: Any) -> str | None:
    if value is None:
        return None
    severity = str(value)
    if severity == "off":
        return None
    return severity


def collect_public_api_diagnostics(
    snapshot: dict[str, str], diff: DiffSummary, settings: dict[str, Any]
) -> list[Diagnostic]:
    """Collect diagnostics for public API hygiene."""
    doc_sev = _severity(settings.get("docstring", "warn"))
    type_sev = _severity(settings.get("type_hints", "warn"))
    test_sev = _severity(settings.get("require_tests", "warn"))

    diagnostics: list[Diagnostic] = []
    public_symbols_found = False

    for path in sorted(snapshot):
        content = snapshot[path]
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        changed_lines = diff.added_lines.get(path, set())
        for node in tree.body:
            if isinstance(node, ast.ClassDef) and _is_public(node.name):
                if node.lineno not in changed_lines:
                    continue
                public_symbols_found = True
                if doc_sev and not ast.get_docstring(node, clean=False):
                    diagnostics.append(
                        Diagnostic(
                            code="GOV_PUBLIC_DOCSTRING",
                            severity=doc_sev,
                            category="docs",
                            message=f"Public class '{node.name}' missing docstring",
                            fix="Add a docstring to the public class.",
                            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
                            evidence=["public_api"],
                        )
                    )
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _is_public(node.name):
                if node.lineno not in changed_lines:
                    continue
                public_symbols_found = True
                if doc_sev and not ast.get_docstring(node, clean=False):
                    diagnostics.append(
                        Diagnostic(
                            code="GOV_PUBLIC_DOCSTRING",
                            severity=doc_sev,
                            category="docs",
                            message=f"Public function '{node.name}' missing docstring",
                            fix="Add a docstring to the public function.",
                            location=DiagnosticLocation(path=path, line=node.lineno, column=0),
                            evidence=["public_api"],
                        )
                    )
                if type_sev:
                    missing = _missing_type_hints(node)
                    if missing:
                        diagnostics.append(
                            Diagnostic(
                                code="GOV_PUBLIC_TYPE_HINT",
                                severity=type_sev,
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
                        )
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
