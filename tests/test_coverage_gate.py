"""Tests for coverage gate helpers."""

from __future__ import annotations

from governor.gate_coverage import coverage_command, parse_coverage


def test_parse_coverage_percent() -> None:
    """Parse integer coverage percent."""
    output = """
    Name    Stmts   Miss  Cover
    ---------------------------
    TOTAL     10      2    80%
    """
    assert parse_coverage(output) == 80.0


def test_parse_coverage_percent_with_decimal() -> None:
    """Parse coverage percent with decimals."""
    output = "TOTAL 100  20  79.5%"
    assert parse_coverage(output) == 79.5


def test_coverage_command_includes_targets() -> None:
    """Ensure coverage command includes include/omit targets."""
    cmd = coverage_command({"include": ["lib", "tests"], "omit": ["*/migrations/*"]})
    assert "--cov" in cmd
    assert "lib" in cmd
    assert "tests" in cmd
    assert "--cov-omit" in cmd
