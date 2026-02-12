"""Tests for `governor config` effective configuration output."""

from __future__ import annotations

from pathlib import Path

import pytest

from governor.cli import main
from governor.v2.commands import init, show_config


def test_show_config_renders_deterministic_table(tmp_path: Path) -> None:
    """Show effective config with key/effective/source columns."""
    init(tmp_path)
    rendered = show_config(tmp_path, color=False)
    lines = rendered.splitlines()

    assert lines[0] == "Effective Governor Configuration"
    assert lines[1].startswith("key")
    assert "source" in lines[1]
    assert "module_name" in rendered
    assert "module_path" in rendered
    assert "gate_order" in rendered
    assert "diagnostics_profile" in rendered
    assert "module_gate_ids" in rendered
    assert "module_diagnostic_ids" in rendered
    assert "diagnostics_profile_keys" in rendered

    # Deterministic row ordering for key policy fields.
    assert rendered.index("module_name") < rendered.index("include_globs")
    assert rendered.index("include_globs") < rendered.index("max_files_changed")


def test_cli_config_command_outputs_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """CLI `governor config` should print effective configuration."""
    init(tmp_path)
    monkeypatch.chdir(tmp_path)

    exit_code = main(["config"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Effective Governor Configuration" in captured.out
    assert "diagnostics_profile" in captured.out
