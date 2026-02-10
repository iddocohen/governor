from __future__ import annotations

from pathlib import Path

import pytest

from governor import autodiscover


def test_parse_labels_and_comments(tmp_path: Path) -> None:
    """Validate label parsing, comment parsing, and path resolution."""
    labels = ["bug", "govern:ABC-2", "govern:ABC-1"]
    assert autodiscover.parse_labels(labels) == "ABC-1"
    assert autodiscover.parse_labels(["enhancement"]) is None

    assert autodiscover.parse_comment("/govern ABC-3") == "ABC-3"
    assert autodiscover.parse_comment("/govern tasks/ABC-4.md") == "ABC-4"
    assert autodiscover.parse_comment("no command here") is None

    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    task_file = tasks_dir / "ABC-1.md"
    task_file.write_text("# task", encoding="utf-8")

    resolved = autodiscover.resolve_task_path(
        "ABC-1", tasks_dir=str(tasks_dir), repo_root=str(tmp_path)
    )
    assert resolved == task_file.resolve()


def test_autodiscover_from_events(tmp_path: Path) -> None:
    """Cover autodiscover event handlers for labels and comments."""
    tasks_dir = tmp_path / "tasks"
    tasks_dir.mkdir()
    task_file = tasks_dir / "ABC-9.md"
    task_file.write_text("# task", encoding="utf-8")

    label_event = {"pull_request": {"labels": [{"name": "govern:ABC-9"}]}}
    assert (
        autodiscover._from_labels(
            label_event, str(tasks_dir), default_task=None, repo_root=str(tmp_path)
        )
        == task_file.resolve()
    )

    fallback = autodiscover._from_labels(
        {"pull_request": {"labels": []}},
        str(tasks_dir),
        default_task=str(task_file),
        repo_root=str(tmp_path),
    )
    assert fallback == Path(task_file)

    with pytest.raises(SystemExit):
        autodiscover._from_labels(
            {"pull_request": {"labels": []}},
            str(tasks_dir),
            default_task=None,
            repo_root=str(tmp_path),
        )

    comment_event = {
        "issue": {"pull_request": {}},
        "comment": {"body": "/govern ABC-9"},
    }
    assert (
        autodiscover._from_comment(comment_event, str(tasks_dir), repo_root=str(tmp_path))
        == task_file.resolve()
    )

    with pytest.raises(SystemExit):
        autodiscover._from_comment(
            {"issue": {"pull_request": {}}}, str(tasks_dir), repo_root=str(tmp_path)
        )
