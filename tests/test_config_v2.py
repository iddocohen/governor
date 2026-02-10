from governor.config import load_config


def test_config_v2_profile_loaded():
    """Test case."""
    config = load_config("governor.yaml")
    assert config.schema_version == 2
    assert "governor_self" in config.profiles
    profile = config.profiles["governor_self"]
    assert "diff_budgets" in profile.policies
    assert "format" in profile.gates
    assert profile.gates["format"].kind == "shell"
