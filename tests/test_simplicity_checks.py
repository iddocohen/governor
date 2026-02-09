from __future__ import annotations

from governor.config import Config
from governor.diff import DiffResult
from governor.policy import evaluate_policy
from governor.tasks import Task


def _task() -> Task:
    """Create a minimal task for simplicity checks."""
    return Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=[],
        forbidden_paths=[],
        required_gates=[],
        optional_gates=[],
        acceptance_criteria=[],
        outputs={},
        max_function_lines=None,
        max_files_changed=None,
        max_lines_changed=None,
        max_lines_added=None,
        max_lines_removed=None,
        body="",
    )


def _diff(paths: list[str]) -> DiffResult:
    """Create a diff result for the given paths."""
    unique_paths = list(dict.fromkeys(paths))
    return DiffResult(
        changed_files=unique_paths,
        total_added=len(unique_paths),
        total_removed=0,
        changed_lines={path: {1} for path in unique_paths},
    )


def test_simplicity_failures(tmp_path):
    """Simplicity limits should raise failures when exceeded."""
    code = """
def f(a, b, c, d, e, f):
    if a:
        if b:
            return 1
    if c and d and e and f:
        return 2
    return 3
"""
    file_path = tmp_path / "mod.py"
    file_path.write_text(code)
    diff = _diff(["mod.py"])
    config = Config(
        simplicity={
            "max_function_lines": 5,
            "max_branches": 2,
            "max_nesting": 1,
            "max_params": 5,
            "max_returns": 2,
            "max_bool_ops": 2,
            "severity": "fail",
        }
    )
    policy = evaluate_policy(_task(), diff, config, repo_root=str(tmp_path))
    assert any("Simplicity" in r for r in policy.reasons)


def test_simplicity_warns(tmp_path):
    """Simplicity limits should warn when severity is warn."""
    code = """
def g(a, b, c, d, e, f, g):
    return a and b and c and d
"""
    file_path = tmp_path / "mod.py"
    file_path.write_text(code)
    diff = _diff(["mod.py"])
    config = Config(
        simplicity={
            "max_params": 5,
            "max_bool_ops": 2,
            "severity": "warn",
        }
    )
    policy = evaluate_policy(_task(), diff, config, repo_root=str(tmp_path))
    assert any("Simplicity" in w for w in policy.warnings)
