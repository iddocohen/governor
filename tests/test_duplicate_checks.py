from __future__ import annotations

from governor.config import Config
from governor.diff import DiffResult
from governor.policy import evaluate_policy
from governor.tasks import Task


def _task() -> Task:
    """Create a minimal task for policy checks."""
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
    return DiffResult(
        changed_files=paths,
        total_added=len(paths),
        total_removed=0,
        changed_lines={path: {1} for path in paths},
    )


def test_duplicate_files_detected(tmp_path):
    """Detect identical file contents for changed files."""
    (tmp_path / "a.txt").write_text("same\n")
    (tmp_path / "b.txt").write_text("same\n")
    diff = _diff(["a.txt"])
    config = Config(detect_duplicate_files=True, duplicate_file_severity="fail")
    policy = evaluate_policy(_task(), diff, config, repo_root=str(tmp_path))
    assert any("Duplicate file content" in r for r in policy.reasons)


def test_duplicate_functions_detected(tmp_path):
    """Detect identical function bodies across Python files."""
    code = "def add(a, b):\n    return a + b\n"
    (tmp_path / "f1.py").write_text(code)
    (tmp_path / "f2.py").write_text(code)
    diff = _diff(["f1.py"])
    config = Config(detect_duplicate_functions=True, duplicate_function_severity="warn")
    policy = evaluate_policy(_task(), diff, config, repo_root=str(tmp_path))
    assert any("Duplicate function body" in w for w in policy.warnings)


def test_duplicate_folders_detected(tmp_path):
    """Detect identical folder contents for changed directories."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    (tmp_path / "a" / "x.txt").write_text("same\n")
    (tmp_path / "b" / "x.txt").write_text("same\n")
    diff = _diff(["a/x.txt"])
    config = Config(detect_duplicate_folders=True, duplicate_folder_severity="fail")
    policy = evaluate_policy(_task(), diff, config, repo_root=str(tmp_path))
    assert any("Duplicate folder content" in r for r in policy.reasons)
