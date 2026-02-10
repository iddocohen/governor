from governor.tasks import load_task


def test_task_front_matter():
    """Test case."""
    task = load_task("tasks/SELF-GOVERN.md")
    assert task.task_id == "SELF-GOVERN"
    assert task.intent == "self_dogfood"
    assert task.acceptance_criteria
