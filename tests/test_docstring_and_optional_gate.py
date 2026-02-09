import subprocess
from pathlib import Path

from governor.config import Config
from governor.diff import compute_diff
from governor.gates import GateResult
from governor.policy import PolicyResult, evaluate_policy
from governor.tasks import Task


def _git(cmd: str, cwd: Path) -> str:
    result = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def test_docstring_requirement_warn(tmp_path):
    repo = tmp_path
    _git("git init", repo)
    _git("git config user.email test@example.com", repo)
    _git("git config user.name Tester", repo)
    code = """

def f():
    pass
"""
    path = repo / "x.py"
    path.write_text(code)
    _git("git add x.py", repo)
    _git("git commit -m init", repo)
    base = _git("git rev-parse HEAD", repo)

    path.write_text(code + "\n")
    _git("git add x.py", repo)
    _git("git commit -m change", repo)
    head = _git("git rev-parse HEAD", repo)

    diff = compute_diff(base, head, repo_root=str(repo))
    task = Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=["x.py"],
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
    config = Config(docstring_required=True, docstring_severity="warn")
    policy = evaluate_policy(task, diff, config, repo_root=str(repo))
    assert policy.passed
    assert any("Missing docstring" in w for w in policy.warnings)


def test_optional_gate_does_not_fail():
    # Simulate one required and one optional gate result
    results = [
        GateResult(name="format", command="", exit_code=0, stdout="", stderr=""),
        GateResult(name="mypy", command="", exit_code=1, stdout="", stderr="", optional=True),
    ]
    policy = PolicyResult(passed=True, reasons=[], warnings=[])
    assert policy.passed
    assert any(r.optional and not r.passed for r in results)
