from __future__ import annotations

from governor.diff import DiffResult
from governor.slop_checks import changed_python_files, public_symbol_issues, slop_diff_issues


def _diff(paths: list[str], changed_lines: dict[str, set[int]]) -> DiffResult:
    """Build a minimal diff result."""
    return DiffResult(
        changed_files=paths,
        total_added=sum(len(lines) for lines in changed_lines.values()),
        total_removed=0,
        changed_lines=changed_lines,
    )


def test_changed_python_files_filters():
    """changed_python_files should return only Python paths."""
    diff = _diff(["a.py", "README.md"], {"a.py": {1}, "README.md": {1}})
    assert changed_python_files(diff) == ["a.py"]


def test_public_symbol_requires_docstring_and_hints(tmp_path):
    """Public symbols should require docstrings and type hints."""
    path = tmp_path / "mod.py"
    path.write_text("def Public(x):\n    return x\n")
    diff = _diff(["mod.py"], {"mod.py": {1}})
    issues = public_symbol_issues(
        diff,
        repo_root=str(tmp_path),
        settings={"require_docstring": True, "require_type_hints": True, "require_tests": False},
    )
    assert any("missing docstring" in issue for issue in issues)
    assert any("missing type hints" in issue for issue in issues)


def test_public_symbol_requires_tests(tmp_path):
    """New public symbols should require tests to change."""
    path = tmp_path / "mod.py"
    path.write_text(
        '"""\nmodule\n"""\n\ndef Public(x: int) -> int:\n    """Doc."""\n    return x\n'
    )
    diff = _diff(["mod.py"], {"mod.py": {5}})
    issues = public_symbol_issues(
        diff,
        repo_root=str(tmp_path),
        settings={"require_tests": True},
    )
    assert any("require tests" in issue for issue in issues)


def test_junk_markers_scoped_to_changed_lines(tmp_path):
    """Junk markers should only be flagged on changed lines."""
    path = tmp_path / "notes.txt"
    path.write_text("TODO: old\nok\n")
    diff = _diff(["notes.txt"], {"notes.txt": {2}})
    issues = slop_diff_issues(
        diff,
        repo_root=str(tmp_path),
        settings={
            "forbid_todos": True,
            "forbid_debug_prints": False,
            "forbid_commented_code": False,
            "duplicate_block_min_lines": 4,
        },
    )
    assert not issues


def test_debug_print_detection(tmp_path):
    """Debug print statements should be flagged on changed lines."""
    path = tmp_path / "mod.py"
    path.write_text("print('hi')\n")
    diff = _diff(["mod.py"], {"mod.py": {1}})
    issues = slop_diff_issues(
        diff,
        repo_root=str(tmp_path),
        settings={
            "forbid_todos": False,
            "forbid_debug_prints": True,
            "forbid_commented_code": False,
            "duplicate_block_min_lines": 4,
        },
    )
    assert any("Debug print" in issue for issue in issues)


def test_duplicate_block_detection(tmp_path):
    """Duplicate blocks in changed lines should be flagged."""
    file_a = tmp_path / "a.py"
    file_b = tmp_path / "b.py"
    block = "def f(x):\n    return x\n"
    file_a.write_text(block)
    file_b.write_text(block)
    diff = _diff(["a.py", "b.py"], {"a.py": {1, 2}, "b.py": {1, 2}})
    issues = slop_diff_issues(
        diff,
        repo_root=str(tmp_path),
        settings={
            "forbid_todos": False,
            "forbid_debug_prints": False,
            "forbid_commented_code": False,
            "duplicate_block_min_lines": 2,
            "duplicate_block_max_occurrences": 1,
        },
    )
    assert any("Duplicate added block" in issue for issue in issues)
