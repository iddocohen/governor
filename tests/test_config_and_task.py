"""Tests for configuration and task loading."""

from __future__ import annotations

from governor.config import load_config
from governor.tasks import load_task


def test_config_loads() -> None:
    """Load governor.intent.yaml and assert key sections."""
    config = load_config("governor.intent.yaml")
    assert config.version == 1
    assert "self_dogfood" in config.intents
    assert "default" in config.diagnostics_profiles
    assert "format" in config.gates
    assert "pyright" in config.gates


def test_task_loads() -> None:
    """Load the SELF-GOVERN task and verify front matter."""
    task = load_task("tasks/SELF-GOVERN.md")
    assert task.task_id == "SELF-GOVERN"
    assert task.intent == "self_dogfood"
    assert task.acceptance_criteria
    assert task.diagnostics_profile == "default"
    assert task.diagnostics_enforce is False
