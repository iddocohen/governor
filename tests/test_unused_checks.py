import subprocess
from pathlib import Path

from governor.config import Config
from governor.diff import compute_diff
from governor.policy import evaluate_policy
from governor.tasks import Task


def _git(cmd: str, cwd: Path) -> str:
    result = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def test_unused_function_detects(tmp_path):
    repo = tmp_path
    _git("git init", repo)
    _git("git config user.email test@example.com", repo)
    _git("git config user.name Tester", repo)

    f = repo / "a.py"
    f.write_text(
        """

def used():
    return 1

used()
"""
    )
    _git("git add a.py", repo)
    _git("git commit -m init", repo)
    base = _git("git rev-parse HEAD", repo)

    f.write_text(
        """

def used():
    return 1

def unused_func():
    return 2

used()
"""
    )
    _git("git add a.py", repo)
    _git("git commit -m change", repo)
    head = _git("git rev-parse HEAD", repo)

    diff = compute_diff(base, head, repo_root=str(repo))
    task = Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=["a.py"],
        forbidden_paths=[],
        required_gates=[],
        optional_gates=[],
        acceptance_criteria=[],
        outputs={},
        max_function_lines=None,
        body="",
    )
    config = Config(detect_unused_functions=True, unused_function_severity="warn")
    policy = evaluate_policy(task, diff, config, repo_root=str(repo))
    assert any("Unused function" in w for w in policy.warnings)


def test_unused_file_detects(tmp_path):
    repo = tmp_path
    _git("git init", repo)
    _git("git config user.email test@example.com", repo)
    _git("git config user.name Tester", repo)

    main = repo / "main.py"
    dead = repo / "dead.py"
    main.write_text("print('hi')\n")
    dead.write_text("print('bye')\n")
    _git("git add .", repo)
    _git("git commit -m init", repo)
    base = _git("git rev-parse HEAD", repo)

    dead.write_text("print('bye again')\n")
    _git("git add dead.py", repo)
    _git("git commit -m change", repo)
    head = _git("git rev-parse HEAD", repo)

    diff = compute_diff(base, head, repo_root=str(repo))
    task = Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=["dead.py", "main.py"],
        forbidden_paths=[],
        required_gates=[],
        optional_gates=[],
        acceptance_criteria=[],
        outputs={},
        max_function_lines=None,
        body="",
    )
    config = Config(detect_unused_files=True, unused_file_severity="warn")
    policy = evaluate_policy(task, diff, config, repo_root=str(repo))
    assert any("Possibly unused file" in w for w in policy.warnings)
