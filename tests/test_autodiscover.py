import pytest
from governor.autodiscover import parse_comment, parse_labels, resolve_task_path


def test_parse_labels_picks_lex_smallest():
    labels = ["bug", "govern:TASK-200", "govern:TASK-123"]
    assert parse_labels(labels) == "TASK-123"


def test_parse_labels_none_when_absent():
    assert parse_labels(["bug", "enhancement"]) is None


def test_parse_comment_accepts_command():
    assert parse_comment("/govern TASK-123") == "TASK-123"
    assert parse_comment("/govern tasks/TASK-123.md") == "TASK-123"


def test_parse_comment_rejects_invalid():
    assert parse_comment("/govern not-an-id") is None


def test_resolve_task_path_valid(tmp_path):
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    (tasks / "TASK-1.md").write_text("---\ntask_id: TASK-1\n---")
    path = resolve_task_path("TASK-1", tasks_dir=str(tasks), repo_root=str(tmp_path))
    assert path.exists()


def test_resolve_task_path_raises(tmp_path):
    tasks = tmp_path / "tasks"
    tasks.mkdir()
    with pytest.raises(FileNotFoundError):
        resolve_task_path("TASK-9", tasks_dir=str(tasks), repo_root=str(tmp_path))
