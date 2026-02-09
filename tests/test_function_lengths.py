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


def _make_repo_with_long_func(tmp_path: Path) -> tuple[Path, str, str]:
    repo = tmp_path
    _git("git init", repo)
    _git("git config user.email test@example.com", repo)
    _git("git config user.name Tester", repo)

    target = repo / "mod.py"
    target.write_text(
        """

def short():
    return 1

"""
    )
    _git("git add mod.py", repo)
    _git("git commit -m init", repo)
    base = _git("git rev-parse HEAD", repo)

    # Add a long function (80 lines)
    body = "\n".join(["    pass" for _ in range(80)])
    target.write_text(
        f"""

def short():
    return 1

def long_func():
{body}
"""
    )
    _git("git add mod.py", repo)
    _git("git commit -m 'add long'", repo)
    head = _git("git rev-parse HEAD", repo)
    return repo, base, head


def test_function_length_policy(tmp_path):
    repo, base, head = _make_repo_with_long_func(tmp_path)
    diff = compute_diff(base, head, repo_root=str(repo))
    task = Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=["mod.py"],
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

    config = Config(max_function_lines=50)
    policy = evaluate_policy(task, diff, config, repo_root=str(repo))
    assert not policy.passed
    assert any("Function too long" in r for r in policy.reasons)

    config_ok = Config(max_function_lines=90)
    policy_ok = evaluate_policy(task, diff, config_ok, repo_root=str(repo))
    assert policy_ok.passed
