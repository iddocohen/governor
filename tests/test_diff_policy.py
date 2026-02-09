import subprocess

from governor.config import Config
from governor.diff import compute_diff
from governor.policy import evaluate_policy
from governor.tasks import Task


def _git(cmd, cwd):
    result = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()


def test_diff_and_policy(tmp_path):
    repo = tmp_path
    _git("git init", repo)
    _git("git config user.email test@example.com", repo)
    _git("git config user.name Tester", repo)

    file_path = repo / "README.md"
    file_path.write_text("hello\n")
    _git("git add README.md", repo)
    _git("git commit -m 'init'", repo)
    base_sha = _git("git rev-parse HEAD", repo)

    file_path.write_text("hello world\nnew line\n")
    _git("git add README.md", repo)
    _git("git commit -m 'update'", repo)
    head_sha = _git("git rev-parse HEAD", repo)

    diff = compute_diff(base_sha, head_sha, repo_root=str(repo))
    assert diff.changed_files == ["README.md"]
    assert diff.total_lines == 3
    assert diff.changed_lines["README.md"]  # non-empty

    task = Task(
        task_id="T",
        title="",
        risk_level="low",
        allowed_paths=["README.md"],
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
    config = Config(max_files_changed=5, max_lines_changed=5)
    policy = evaluate_policy(task, diff, config, repo_root=str(repo))
    assert policy.passed

    config2 = Config(max_files_changed=1, max_lines_changed=1)
    policy2 = evaluate_policy(task, diff, config2, repo_root=str(repo))
    assert not policy2.passed
    assert any("Too many lines" in r for r in policy2.reasons)

    config3 = Config(max_lines_added=1, max_lines_removed=5)
    policy3 = evaluate_policy(task, diff, config3, repo_root=str(repo))
    assert not policy3.passed
    assert any("Too many lines added" in r for r in policy3.reasons)
