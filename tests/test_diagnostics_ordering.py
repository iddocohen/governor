"""Diagnostics ordering and truncation tests."""

from __future__ import annotations

from governor.diagnostics.engine import limit_diagnostics, sort_diagnostics
from governor.diagnostics.model import Diagnostic, DiagnosticLocation


def test_sorting_by_severity_category_and_location() -> None:
    """Ensure diagnostics are ordered deterministically."""
    diagnostics = [
        Diagnostic(
            code="GOV_B",
            severity="warn",
            category="risk",
            message="b",
            fix="",
            location=DiagnosticLocation(path="b.py", line=2, column=1),
        ),
        Diagnostic(
            code="GOV_A",
            severity="error",
            category="maintainability",
            message="a",
            fix="",
            location=DiagnosticLocation(path="a.py", line=1, column=1),
        ),
        Diagnostic(
            code="GOV_C",
            severity="info",
            category="docs",
            message="c",
            fix="",
            location=DiagnosticLocation(path="a.py", line=2, column=1),
        ),
    ]
    ordered = sort_diagnostics(diagnostics)
    codes = [diag.code for diag in ordered]
    assert codes == ["GOV_A", "GOV_B", "GOV_C"]


def test_limit_per_category() -> None:
    """Ensure per-category limits truncate output deterministically."""
    diagnostics = [
        Diagnostic(
            code="GOV_ONE",
            severity="warn",
            category="risk",
            message="one",
            fix="",
            location=None,
        ),
        Diagnostic(
            code="GOV_TWO",
            severity="warn",
            category="risk",
            message="two",
            fix="",
            location=None,
        ),
        Diagnostic(
            code="GOV_THREE",
            severity="warn",
            category="docs",
            message="three",
            fix="",
            location=None,
        ),
    ]
    limited, truncated = limit_diagnostics(diagnostics, {"limits": {"per_category": 1}})
    codes = [diag.code for diag in limited]
    assert truncated is True
    assert codes == ["GOV_ONE", "GOV_THREE"]
