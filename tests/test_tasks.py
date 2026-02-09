import textwrap

import pytest

from governor.config import Config
from governor.tasks import TaskParseError, load_task, load_task_body, load_task_from_registry


def test_loads_front_matter(tmp_path):
    """Task loader should parse front matter and body."""
    task_file = tmp_path / "task.md"
    task_file.write_text(
        textwrap.dedent(
            """
            ---
            task_id: T-1
            title: Demo
            risk_level: low
            allowed_paths: [src/]
            forbidden_paths: []
            required_gates: [tests]
            acceptance_criteria: [ok]
            outputs: {foo: bar}
            ---
            Body text
            """
        ).strip()
    )

    task = load_task(str(task_file))
    assert task.task_id == "T-1"
    assert task.outputs == {"foo": "bar"}
    assert "Body" in task.body


def test_missing_front_matter_fields(tmp_path):
    """Missing front matter fields should raise."""
    task_file = tmp_path / "bad.md"
    task_file.write_text("---\ntask_id: x\n---\nbody")
    with pytest.raises(TaskParseError):
        load_task(str(task_file))


def test_load_task_from_registry_merges_defaults(tmp_path):
    """Registry task should merge defaults and profiles."""
    body = tmp_path / "body.md"
    body.write_text("body text")
    cfg = Config(
        task_defaults={
            "allowed_paths": ["lib/"],
            "forbidden_paths": [],
            "required_gates": ["tests"],
            "optional_gates": [],
            "acceptance_criteria": ["ok"],
            "outputs": {},
        },
        risk_profiles={
            "high": {
                "risk_level": "high",
                "required_gates": ["tests", "lint"],
            }
        },
        tasks={
            "TASK-1": {
                "title": "Demo",
                "risk_profile": "high",
                "required_gates": ["tests", "lint", "format"],
                "body_path": str(body),
            }
        },
    )
    task = load_task_from_registry("TASK-1", cfg, repo_root=str(tmp_path))
    assert task.task_id == "TASK-1"
    assert task.title == "Demo"
    assert task.risk_level == "high"
    assert task.required_gates == ["tests", "lint", "format"]
    assert task.allowed_paths == ["lib/"]
    assert task.body == "body text"


def test_load_task_body_rejects_front_matter(tmp_path):
    """Body files must not contain front matter."""
    body = tmp_path / "body.md"
    body.write_text("---\nfoo: bar\n---\ntext")
    with pytest.raises(TaskParseError):
        load_task_body(str(body))
