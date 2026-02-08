import textwrap

import pytest

from governor.tasks import TaskParseError, load_task


def test_loads_front_matter(tmp_path):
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
    task_file = tmp_path / "bad.md"
    task_file.write_text("---\ntask_id: x\n---\nbody")
    with pytest.raises(TaskParseError):
        load_task(str(task_file))
