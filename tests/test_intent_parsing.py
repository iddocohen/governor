from governor.intent import load_intent


def test_intent_loads():
    """Test case."""
    intent = load_intent("self_dogfood")
    assert intent.intent_id == "self_dogfood"
    assert intent.profile == "governor_self"
    assert "format" in intent.require
    assert intent.scope_include
    assert intent.scope_exclude
