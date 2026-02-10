from governor.config import load_config
from governor.intent import load_intent
from governor.run import _deep_merge


def test_policy_merge_overrides():
    """Test case."""
    config = load_config("governor.yaml")
    intent = load_intent("self_dogfood")
    profile = config.profiles[intent.profile]
    merged = _deep_merge(profile.policies, intent.overrides)
    assert merged["diff_budgets"] == profile.policies["diff_budgets"]
