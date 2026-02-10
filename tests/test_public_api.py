"""Public API diagnostics tests."""

from __future__ import annotations

from governor.diagnostics.public_api import collect_public_api_diagnostics
from governor.diff import DiffSummary


def test_public_api_without_tests_warns() -> None:
    """Warn when public API changes lack tests."""
    snapshot = {"mod.py": "def public_func():\n    return 1\n"}
    diff = DiffSummary(
        changed_files=["mod.py"],
        total_added=2,
        total_removed=0,
        file_stats={"mod.py": (2, 0)},
        added_lines={"mod.py": {1, 2}},
        removed_lines={"mod.py": set()},
    )
    diagnostics = collect_public_api_diagnostics(
        snapshot,
        diff,
        {
            "docstring": "off",
            "type_hints": "off",
            "require_tests": "warn",
        },
    )
    codes = {diag.code for diag in diagnostics}
    assert "GOV_PUBLIC_TESTS" in codes
