import pytest

from governor.render import TemplateError, render_template


def test_basic_substitution():
    template = "Hello {{ outputs['TASK'].name }}"
    out, event = render_template(template, {"outputs": {"TASK": {"name": "World"}}})
    assert out == "Hello World"
    assert event.variables == ["outputs['TASK'].name"]


def test_undefined_variable_errors():
    with pytest.raises(TemplateError):
        render_template("{{ outputs['X'].missing }}", {"outputs": {}})


def test_default_filter_used():
    out, _ = render_template(
        "{{ outputs['X'].missing | default('fallback') }}",
        {"outputs": {"X": {}}},
    )
    assert out == "fallback"


def test_block_tags_forbidden():
    with pytest.raises(TemplateError):
        render_template("{% for x in y %}", {"outputs": {}})


def test_replace_filter():
    out, _ = render_template(
        "{{ outputs['T'].slug | replace(' ', '-') | lower }}",
        {"outputs": {"T": {"slug": "Hello World"}}},
    )
    assert out == "hello-world"
