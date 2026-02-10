"""Risk diagnostics tests."""

from __future__ import annotations

from governor.diagnostics.risk import collect_risk_diagnostics
from governor.diff import DiffSummary


def test_risk_diagnostics_include_churn_spread_entropy_and_dirs() -> None:
    """Compute churn and spread diagnostics for diff signals."""
    diff = DiffSummary(
        changed_files=["lib/a.py", "src/b.py"],
        total_added=120,
        total_removed=80,
        file_stats={
            "lib/a.py": (60, 10),
            "src/b.py": (40, 20),
        },
        added_lines={},
        removed_lines={},
    )
    diagnostics, signals = collect_risk_diagnostics(
        diff,
        {
            "churn_file_warn": 50,
            "churn_file_error": 100,
            "spread_warn": 2,
            "spread_error": 4,
            "dir_spread_warn": 2,
            "dir_spread_error": 4,
            "entropy_warn": 0.5,
            "entropy_error": 2.0,
        },
    )
    codes = {diag.code for diag in diagnostics}
    assert "GOV_CHURN_RISK" in codes
    assert "GOV_CHANGE_SPREAD" in codes
    assert "GOV_DIR_SPREAD" in codes
    assert signals.dirs_touched == 2
