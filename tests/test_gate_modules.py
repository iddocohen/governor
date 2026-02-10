from __future__ import annotations

from pathlib import Path

from governor.diff import DiffResult
from governor.gates import complexity, doc_public_symbols, docstrings, safe_interpolation, slop_diff


def _write(path: Path, content: str) -> None:
    """Write content to a path, creating parents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_gate_modules(tmp_path: Path) -> None:
    """Cover gate run functions with a minimal diff."""
    _write(
        tmp_path / "mod.py",
        "def api(x, y):\n    return x + y\n# TODO: fix\n",
    )
    diff = DiffResult(
        changed_files=["mod.py"],
        total_added=3,
        total_removed=0,
        changed_lines={"mod.py": {1, 2, 3}},
        file_stats={},
    )
    policies = {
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
            "forbid_todos": True,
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

    ok, message = docstrings.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Missing docstring" in message

    ok, message = doc_public_symbols.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Public function missing" in message

    ok, message = complexity.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "max_params" in message

    ok, message = slop_diff.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert not ok
    assert "Junk marker" in message

    ok, message = safe_interpolation.run(repo_root=str(tmp_path), diff=diff, policies=policies)
    assert ok
    assert message == ""
