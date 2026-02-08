from governor.config import Config


def test_parses_severity_dicts():
    data = {
        "docstring_required": {"value": True, "severity": "warn"},
        "min_comment_ratio": {"value": 0.2, "severity": "fail"},
        "detect_unused_functions": {"value": True},
        "detect_unused_files": {"value": False, "severity": "warn"},
    }
    cfg = Config.from_dict(data)
    assert cfg.docstring_required is True
    assert cfg.docstring_severity == "warn"
    assert cfg.min_comment_ratio == 0.2
    assert cfg.comment_ratio_severity == "fail"
    assert cfg.detect_unused_functions is True
    # default severity to fail when missing
    assert cfg.unused_function_severity == "fail"
    assert cfg.detect_unused_files is False
    assert cfg.unused_file_severity == "warn"
