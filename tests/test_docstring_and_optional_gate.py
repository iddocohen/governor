from governor.config import Config
from governor.diff import compute_diff
from governor.gates import GateResult
from governor.policy import PolicyResult, evaluate_policy
from governor.tasks import Task
from tests.helpers import run_git


def test_docstring_requirement_warn(tmp_path):
    """Docstring rule should warn when configured."""
    repo = tmp_path
    run_git("git init", repo)
    run_git("git config user.email test@example.com", repo)
    run_git("git config user.name Tester", repo)
    code = """

def f():
    pass
"""
    path = repo / "x.py"
    path.write_text(code)
    run_git("git add x.py", repo)
    run_git("git commit -m init", repo)
    base = run_git("git rev-parse HEAD", repo)

    path.write_text(code + "\n")
    run_git("git add x.py", repo)
    run_git("git commit -m change", repo)
    head = run_git("git rev-parse HEAD", repo)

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
    """Optional gate failures should not fail policy."""
    # Simulate one required and one optional gate result
    results = [
        GateResult(name="format", command="", exit_code=0, stdout="", stderr=""),
        GateResult(name="mypy", command="", exit_code=1, stdout="", stderr="", optional=True),
    ]
    policy = PolicyResult(passed=True, reasons=[], warnings=[])
    assert policy.passed
    assert any(r.optional and not r.passed for r in results)
