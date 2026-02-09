from pathlib import Path

from governor.config import Config
from governor.diff import compute_diff
from governor.policy import evaluate_policy
from governor.tasks import Task
from tests.helpers import run_git


def _init_repo(repo: Path) -> None:
    """Initialize a git repo with user config."""
    run_git("git init", repo)
    run_git("git config user.email test@example.com", repo)
    run_git("git config user.name Tester", repo)


def _commit_readme(repo: Path, content: str, message: str) -> str:
    """Write README.md and commit, returning the commit sha."""
    file_path = repo / "README.md"
    file_path.write_text(content)
    run_git("git add README.md", repo)
    run_git(f"git commit -m {message}", repo)
    return run_git("git rev-parse HEAD", repo)


def _basic_task() -> Task:
    """Create a minimal task for policy checks."""
    return Task(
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


def test_diff_and_policy(tmp_path):
    """Diff and policy checks should track size thresholds."""
    repo = Path(tmp_path)
    _init_repo(repo)
    base_sha = _commit_readme(repo, "hello\n", "init")
    head_sha = _commit_readme(repo, "hello world\nnew line\n", "update")

    diff = compute_diff(base_sha, head_sha, repo_root=str(repo))
    assert diff.changed_files == ["README.md"]
    assert diff.total_lines == 3
    assert diff.changed_lines["README.md"]  # non-empty

    task = _basic_task()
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
