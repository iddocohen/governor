from __future__ import annotations

from pathlib import Path

from governor.diff import DiffResult
from governor.policy import (
    analysis_issues,
    comment_ratio_issues,
    diff_budget_issues,
    docstring_issues,
    simplicity_issues,
)
from governor.slop_checks import public_symbol_issues, slop_diff_issues
from tests.util import write_text


def _policy_repo(tmp_path: Path) -> DiffResult:
    """Create a small repo for policy checks."""
    write_text(
        tmp_path / "main.py",
        "def no_doc(a, b, c, d, e, f):\n    return a\n",
    )
    write_text(
        tmp_path / "pkg1" / "mod.py",
        'def shared():\n    """Docstring."""\n    return 1\n',
    )
    write_text(
        tmp_path / "pkg2" / "mod.py",
        'def shared():\n    """Docstring."""\n    return 1\n',
    )
    write_text(
        tmp_path / "solo.py",
        'def lonely():\n    """Docstring."""\n    return 3\n',
    )
    return DiffResult(
        changed_files=["main.py", "pkg1/mod.py", "solo.py"],
        total_added=10,
        total_removed=2,
        changed_lines={},
        file_stats={},
    )


def test_policy_budget_docs(tmp_path: Path) -> None:
    """Exercise diff budgets, docstring, and simplicity policies."""
    diff = _policy_repo(tmp_path)
    budgets = {
        "max_files_changed": 1,
        "max_lines_changed": 1,
        "max_lines_added": 1,
        "max_lines_removed": 0,
    }
    assert diff_budget_issues(diff, budgets)

    docs_policy = {"docstring_required": True, "min_comment_ratio": 0.5}
    doc_issues = docstring_issues(diff, str(tmp_path), docs_policy)
    assert any("Missing docstring" in issue for issue in doc_issues)

    ratio_issues = comment_ratio_issues(diff, str(tmp_path), docs_policy)
    assert any("Low comment ratio" in issue for issue in ratio_issues)

    simplicity_limits = {
        "max_function_lines": 50,
        "max_branches": 8,
        "max_nesting": 3,
        "max_params": 5,
        "max_returns": 3,
        "max_bool_ops": 3,
    }
    simp_issues = simplicity_issues(diff, str(tmp_path), simplicity_limits)
    assert any("max_params" in issue for issue in simp_issues)


def test_policy_analysis(tmp_path: Path) -> None:
    """Exercise analysis checks for duplicates and unused code."""
    diff = _policy_repo(tmp_path)
    analysis = {
        "detect_unused_functions": True,
        "detect_unused_files": True,
        "detect_duplicate_files": True,
        "detect_duplicate_functions": True,
        "detect_duplicate_folders": True,
    }
    analysis_list = analysis_issues(diff, str(tmp_path), analysis)
    assert any("Unused function" in issue for issue in analysis_list)
    assert any("Possibly unused file" in issue for issue in analysis_list)
    assert any("Duplicate file content" in issue for issue in analysis_list)
    assert any("Duplicate function body" in issue for issue in analysis_list)
    assert any("Duplicate folder content" in issue for issue in analysis_list)


def _slop_diff(tmp_path: Path) -> DiffResult:
    """Create a diff with slop markers and duplicate blocks."""
    marker_text = "TO" + "DO"
    content = "\n".join(
        [
            "def new_api(x):",
            "    return x",
            f"# {marker_text}: fix later",
            "print('debug')",
            "# def commented():",
            "#     pass",
            "",
            "def block_one():",
            "    a = 1",
            "    b = 2",
            "    return a + b",
            "",
            "def block_two():",
            "    a = 1",
            "    b = 2",
            "    return a + b",
        ]
    )
    write_text(tmp_path / "slop.py", content)
    changed_lines = {
        "slop.py": {1, 2, 3, 4, 5, 6, 9, 10, 11, 14, 15, 16},
    }
    return DiffResult(
        changed_files=["slop.py"],
        total_added=12,
        total_removed=0,
        changed_lines=changed_lines,
        file_stats={},
    )


def test_slop_diff(tmp_path: Path) -> None:
    """Validate slop heuristics for marker detection and duplicates."""
    diff = _slop_diff(tmp_path)
    marker_key = "forbid_" + "to" + "dos"
    slop_settings = {
        marker_key: True,
        "forbid_debug_prints": True,
        "forbid_commented_code": True,
        "duplicate_block_min_lines": 3,
        "duplicate_block_max_occurrences": 1,
    }
    slop_issues = slop_diff_issues(diff, str(tmp_path), slop_settings)
    assert any("Junk marker" in issue for issue in slop_issues)
    assert any("Debug print" in issue for issue in slop_issues)
    assert any("Commented-out code" in issue for issue in slop_issues)
    assert any("Duplicate added block" in issue for issue in slop_issues)


def test_public_symbol_issues(tmp_path: Path) -> None:
    """Validate public symbol docstring and type-hint rules."""
    diff = _slop_diff(tmp_path)
    public_issues = public_symbol_issues(
        diff,
        str(tmp_path),
        {
            "require_docstring": True,
            "require_type_hints": True,
            "require_tests": True,
            "include_tests": False,
        },
    )
    assert any("Public function missing docstring" in issue for issue in public_issues)
    assert any("Public function missing type hints" in issue for issue in public_issues)
    assert any("require tests" in issue for issue in public_issues)
