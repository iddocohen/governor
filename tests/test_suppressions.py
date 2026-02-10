"""Suppression diagnostics tests."""

from __future__ import annotations

from governor.diagnostics.suppressions import collect_suppression_diagnostics
from governor.diff import DiffSummary


def test_noqa_requires_justification() -> None:
    """Require justification for new noqa suppressions."""
    snapshot = {"mod.py": "x = 1  # noqa\n"}
    diff = DiffSummary(
        changed_files=["mod.py"],
        total_added=1,
        total_removed=0,
        file_stats={"mod.py": (1, 0)},
        added_lines={"mod.py": {1}},
        removed_lines={"mod.py": set()},
    )
    diagnostics = collect_suppression_diagnostics(
        snapshot,
        diff,
        {
            "require_justification": True,
            "justification_token": "justification:",
            "severity": "warn",
        },
        ruff_diagnostics=[],
    )
    assert any(diag.code == "GOV_SUPPRESSION_NEW" for diag in diagnostics)


def test_type_ignore_requires_justification() -> None:
    """Require justification for new type: ignore suppressions."""
    snapshot = {"mod.py": "value = 1  # type: ignore\n"}
    diff = DiffSummary(
        changed_files=["mod.py"],
        total_added=1,
        total_removed=0,
        file_stats={"mod.py": (1, 0)},
        added_lines={"mod.py": {1}},
        removed_lines={"mod.py": set()},
    )
    diagnostics = collect_suppression_diagnostics(
        snapshot,
        diff,
        {
            "require_justification": True,
            "justification_token": "justification:",
            "severity": "warn",
        },
        ruff_diagnostics=[],
    )
    assert any(diag.code == "GOV_SUPPRESSION_NEW" for diag in diagnostics)
