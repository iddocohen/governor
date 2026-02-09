from governor.config import Config


def test_parses_severity_dicts():
    """Config parsing should handle value/severity dicts."""
    data = {
        "docstring_required": {"value": True, "severity": "warn"},
        "min_comment_ratio": {"value": 0.2, "severity": "fail"},
        "detect_unused_functions": {"value": True},
        "detect_unused_files": {"value": False, "severity": "warn"},
        "detect_duplicate_files": {"value": True, "severity": "warn"},
        "detect_duplicate_functions": {"value": True},
        "detect_duplicate_folders": {"value": False, "severity": "fail"},
        "simplicity": {"max_branches": 2, "severity": "warn"},
        "evidence_retention": {"enabled": True, "max_total": 10, "max_per_task": 5},
        "max_lines_added": 10,
        "max_lines_removed": 12,
        "public_api": {"require_docstring": True, "require_type_hints": True},
        "slop_diff_heuristics": {"forbid_todos": True, "duplicate_block_min_lines": 3},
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
    assert cfg.detect_duplicate_files is True
    assert cfg.duplicate_file_severity == "warn"
    assert cfg.detect_duplicate_functions is True
    assert cfg.duplicate_function_severity == "fail"
    assert cfg.detect_duplicate_folders is False
    assert cfg.duplicate_folder_severity == "fail"
    assert cfg.simplicity["max_branches"] == 2
    assert cfg.simplicity["severity"] == "warn"
    assert cfg.evidence_retention["enabled"] is True
    assert cfg.evidence_retention["max_total"] == 10
    assert cfg.evidence_retention["max_per_task"] == 5
    assert cfg.max_lines_added == 10
    assert cfg.max_lines_removed == 12
    assert cfg.public_api["require_docstring"] is True
    assert cfg.public_api["require_type_hints"] is True
    assert cfg.slop_diff_heuristics["forbid_todos"] is True
    assert cfg.slop_diff_heuristics["duplicate_block_min_lines"] == 3
