"""Tests for v2 init and deterministic scope filtering."""

from __future__ import annotations

from pathlib import Path

from governor.v2.commands import init
from governor.v2.config import load_config
from governor.v2.module_schema import MODULE_YAML_SCHEMA_TEXT
from governor.v2.run import apply_scope, resolve_targets


def test_init_creates_expected_structure(tmp_path: Path) -> None:
    """Init should create the expected v2 store, config, and module files."""
    message = init(tmp_path)
    assert "Initialized" in message

    assert (tmp_path / ".governor").is_dir()
    assert (tmp_path / ".governor" / "config.json").exists()
    assert (tmp_path / ".governor" / "index" / "runs.jsonl").exists()
    assert (tmp_path / ".governor" / "index" / "checkpoints.json").exists()
    assert (tmp_path / "modules" / "python.yaml").exists()
    assert (tmp_path / "modules" / "python.schema.yaml").exists()

    config = load_config(tmp_path / ".governor" / "config.json")
    assert config["schema_version"] == 3
    assert config["gate_order"] == ["budgets", "ruff", "pyright", "pytest", "coverage"]


def test_init_refreshes_module_schema_if_stale(tmp_path: Path) -> None:
    """Init should refresh `modules/python.schema.yaml` to current canonical schema."""
    schema_path = tmp_path / "modules" / "python.schema.yaml"
    schema_path.parent.mkdir(parents=True, exist_ok=True)
    schema_path.write_text("stale: true\n", encoding="utf-8")

    init(tmp_path)

    assert schema_path.read_text(encoding="utf-8") == MODULE_YAML_SCHEMA_TEXT


def test_include_exclude_scope_is_deterministic(tmp_path: Path) -> None:
    """Scope filtering should produce deterministic include/exclude results."""
    files = [
        "lib/a.py",
        "lib/b.py",
        "lib/c.txt",
        "docs/readme.md",
        "tests/test_a.py",
    ]
    for rel in files:
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")

    resolved = resolve_targets(tmp_path, ["lib", "docs", "tests"])
    scoped = apply_scope(
        resolved,
        include_globs=["**/*.py", "**/*.md"],
        exclude_globs=["tests/**"],
    )
    assert scoped == ["docs/readme.md", "lib/a.py", "lib/b.py"]
