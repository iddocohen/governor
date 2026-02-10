from governor.gates.safe_interpolation import run


def test_safe_interpolation_policy_valid():
    """Test case."""
    ok, msg = run(
        repo_root=".",
        diff=None,
        policies={
            "template_safety": {
                "forbid_tokens": ["{%", "%}", "{#", "#}"],
                "allow_filters": ["default", "lower", "upper", "replace", "tojson"],
                "undefined_vars": "error",
            }
        },
    )
    assert ok
    assert msg == ""
