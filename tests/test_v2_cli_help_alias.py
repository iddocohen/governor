"""Tests for help alias support in CLI."""

from __future__ import annotations

import pytest

from governor.cli import main


def test_top_level_help_alias(capsys: pytest.CaptureFixture[str]) -> None:
    """`governor help` should print top-level help and return zero."""
    code = main(["help"])
    captured = capsys.readouterr()

    assert code == 0
    assert "Governor v2" in captured.out
    assert "{init,run,checkpoint,compare,stats,config,export,import}" in captured.out


def test_command_help_alias(capsys: pytest.CaptureFixture[str]) -> None:
    """`governor stats help` should print command-level help and return zero."""
    code = main(["stats", "help"])
    captured = capsys.readouterr()

    assert code == 0
    assert "usage:" in captured.out
    assert "stats" in captured.out
    assert "Optional run id or label" in captured.out


def test_prefix_help_alias(capsys: pytest.CaptureFixture[str]) -> None:
    """`governor help stats` should print command-level help and return zero."""
    code = main(["help", "stats"])
    captured = capsys.readouterr()

    assert code == 0
    assert "usage:" in captured.out
    assert "stats" in captured.out


def test_nested_command_help_alias(capsys: pytest.CaptureFixture[str]) -> None:
    """`governor export config help` should print nested command help."""
    code = main(["export", "config", "help"])
    captured = capsys.readouterr()

    assert code == 0
    assert "usage:" in captured.out
    assert "export config" in captured.out


def test_stats_detail_suffix_parses_as_explicit_detail(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """`governor stats <ref> detail` should parse and run command handler."""
    code = main(["stats", "missing-run", "detail"])
    captured = capsys.readouterr()

    assert code == 1
    assert "Unknown run reference: missing-run" in captured.err


def test_run_help_includes_profile_flag(capsys: pytest.CaptureFixture[str]) -> None:
    """`governor run help` should document profile and baseline overrides."""
    code = main(["run", "help"])
    captured = capsys.readouterr()

    assert code == 0
    assert "--profile" in captured.out
    assert "--baseline" in captured.out
