from __future__ import annotations

from pathlib import Path

from governor.diff import DiffResult
from governor.gates import complexity, doc_public_symbols, docstrings, safe_interpolation, slop_diff
from tests.util import write_text


def _sample_diff(tmp_path: Path) -> DiffResult:
    """Create a minimal diff for gate checks."""
    marker_text = "TO" + "DO"
    write_text(
        tmp_path / "mod.py",
        f"def api(x, y):\n    return x + y\n# {marker_text}: fix\n",
    )
    return DiffResult(
        changed_files=["mod.py"],
        total_added=3,
        total_removed=0,
        changed_lines={"mod.py": {1, 2, 3}},
        file_stats={},
    )


def _sample_policies() -> dict[str, object]:
    """Return a policy payload for gate testing."""
    marker_key = "forbid_" + "to" + "dos"
    return {
        "docs_policy": {"docstring_required": True},
        "public_api": {
            "require_docstring": True,
            "require_type_hints": True,
            "require_tests": False,
            "include_tests": False,
        },
        "simplicity": {
            "max_function_lines": 50,
            "max_branches": 8,
            "max_nesting": 3,
            "max_params": 1,
            "max_returns": 3,
            "max_bool_ops": 3,
        },
        "slop_diff": {
            marker_key: True,
            "forbid_debug_prints": True,
            "forbid_commented_code": True,
            "duplicate_block_min_lines": 3,
            "duplicate_block_max_occurrences": 1,
        },
        "template_safety": {
            "forbid_tokens": ["{%", "%}", "{#", "#}"],
            "allow_filters": ["default", "lower", "upper", "replace", "tojson"],
            "undefined_vars": "error",
        },
    }


def test_gate_docstrings(tmp_path: Path) -> None:
    """Fail when docstrings are missing."""
    diff = _sample_diff(tmp_path)
    policies = _sample_policies()
    ok, message = docstrings.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Missing docstring" in message


def test_gate_doc_public_symbols(tmp_path: Path) -> None:
    """Fail when public symbols lack docs or hints."""
    diff = _sample_diff(tmp_path)
    policies = _sample_policies()
    ok, message = doc_public_symbols.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Public function missing" in message


def test_gate_complexity(tmp_path: Path) -> None:
    """Fail when simplicity limits are exceeded."""
    diff = _sample_diff(tmp_path)
    policies = _sample_policies()
    ok, message = complexity.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "max_params" in message


def test_gate_slop_diff(tmp_path: Path) -> None:
    """Fail when diff introduces slop markers."""
    diff = _sample_diff(tmp_path)
    policies = _sample_policies()
    ok, message = slop_diff.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Junk marker" in message


def test_gate_safe_interpolation(tmp_path: Path) -> None:
    """Pass when template policy matches defaults."""
    diff = _sample_diff(tmp_path)
    policies = _sample_policies()
    ok, message = safe_interpolation.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert ok
    assert message == ""
