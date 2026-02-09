import pytest

from governor.render import TemplateError, render_template


def test_basic_substitution():
    """Render basic output substitutions."""
    template = "Hello {{ outputs['TASK'].name }}"
    out, event = render_template(template, {"outputs": {"TASK": {"name": "World"}}})
    assert out == "Hello World"
    assert event.variables == ["outputs['TASK'].name"]


def test_undefined_variable_errors():
    """Undefined variables should raise template errors."""
    with pytest.raises(TemplateError):
        render_template("{{ outputs['X'].missing }}", {"outputs": {}})


def test_default_filter_used():
    """Default filter should provide fallback values."""
    out, _ = render_template(
        "{{ outputs['X'].missing | default('fallback') }}",
        {"outputs": {"X": {}}},
    )
    assert out == "fallback"


@pytest.mark.parametrize(
    "template",
    [
        "{% for x in y %}",
        "{% if x %}",
        "{% macro m() %}",
        "{# comment #}",
    ],
)
def test_block_tags_forbidden(template):
    """Block tags (loops, conditionals, macros, comments) are rejected."""
    with pytest.raises(TemplateError):
        render_template(template, {"outputs": {}})


def test_replace_filter():
    """Replacement filters should be applied in order."""
    out, _ = render_template(
        "{{ outputs['T'].slug | replace(' ', '-') | lower }}",
        {"outputs": {"T": {"slug": "Hello World"}}},
    )
    assert out == "hello-world"
