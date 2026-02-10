"""Template rendering tests."""

from __future__ import annotations

import pytest

from governor.render import TemplateError, render_template, validate_template_policy


def test_render_template_success() -> None:
    """Render a template with safe filters."""
    context = {"outputs": {"TASK": {"value": "Hello"}}}
    rendered, event = render_template("Value: {{ outputs.TASK.value|lower }}", context)
    assert rendered == "Value: hello"
    assert "outputs.TASK.value" in event.variables


def test_render_template_default_filter() -> None:
    """Render with default filter when missing data."""
    context = {"outputs": {"TASK": {}}}
    rendered, _event = render_template(
        "Value: {{ outputs.TASK.missing|default('fallback') }}", context
    )
    assert rendered == "Value: fallback"


def test_render_template_forbidden_tag() -> None:
    """Reject forbidden template tags."""
    with pytest.raises(TemplateError):
        render_template("{% for x in y %}", {"outputs": {}})


def test_template_policy_validation() -> None:
    """Validate default template safety policy."""
    ok, message = validate_template_policy(
        {
            "forbid_tokens": ["{%", "%}", "{#", "#}"],
            "allow_filters": ["default", "lower", "upper", "replace", "tojson"],
            "undefined_vars": "error",
        }
    )
    assert ok
    assert message == ""
