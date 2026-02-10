from governor.render import TemplateError, render_template


def test_render_allows_basic_substitution():
    """Test case."""
    ctx = {"outputs": {"TASK": {"val": "Hello"}}}
    rendered, event = render_template("{{ outputs['TASK'].val }}", ctx)
    assert rendered == "Hello"
    assert event.variables == ["outputs['TASK'].val"]


def test_render_blocks_block_tags():
    """Test case."""
    ctx = {"outputs": {"TASK": {"val": "Hello"}}}
    try:
        render_template("{% for x in y %}", ctx)
    except TemplateError:
        return
    raise AssertionError("Expected TemplateError")


def test_render_default_filter():
    """Test case."""
    ctx = {"outputs": {"TASK": {}}}
    rendered, _ = render_template("{{ outputs['TASK'].missing | default('x') }}", ctx)
    assert rendered == "x"
