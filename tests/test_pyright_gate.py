"""Tests for the pyright gate."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from governor.config import load_config
from governor.gate_pyright import pyright_command, pyright_config, run_pyright
from governor.intent import resolve_intent

CONFIG_TEXT = """
version: 1

env:
  PYTHONHASHSEED: "0"
  TZ: "UTC"
  LC_ALL: "C.UTF-8"

template_safety:
  forbid_tokens: ["{%", "%}", "{#", "#}"]
  allow_filters: ["default", "lower", "upper", "replace", "tojson"]
  undefined_vars: "error"

paths:
  evidence_dir: ".governor/evidence"
  outputs_path: ".governor/outputs.json"
  sarif_path: ".governor/diagnostics.sarif"

gates:
  pyright:
    kind: "python"
    cmd: "governor.gates:run_pyright"

diagnostics_profiles:
  default:
    new_only: true
    fatal_severity: "none"
    diff_scope:
      changed_files_only: true
    pyright:
      mode: "basic"
      include: ["src"]

intents:
  test:
    description: "test"
    scope:
      include: ["**"]
      exclude: []
    gates: []
    diagnostics_profile: "default"
    diagnostics_fatal:
      categories: []
      codes: []
    diff_budgets: {}
    allowed_paths: []
    forbidden_paths: []
"""


def test_pyright_config_builds() -> None:
    """Build a pyright config payload from settings."""
    payload = pyright_config(
        {"mode": "basic", "include": ["lib"], "exclude": ["tests"], "venv": ".venv"}
    )
    assert payload["typeCheckingMode"] == "basic"
    assert payload["include"] == ["lib"]
    assert payload["exclude"] == ["tests"]
    assert payload["venv"] == ".venv"


def test_pyright_command_fallback() -> None:
    """Ensure the pyright command resolves to an executable."""
    cmd = pyright_command()
    assert cmd


def test_run_pyright_writes_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Run pyright gate with a mocked subprocess."""
    (tmp_path / "governor.intent.yaml").write_text(CONFIG_TEXT, encoding="utf-8")
    config = load_config(str(tmp_path / "governor.intent.yaml"))
    intent = resolve_intent(config, "test")

    def fake_run(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args[0], 0, "ok", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    monkeypatch.setattr("governor.gate_pyright.shutil.which", lambda _name: "/usr/bin/pyright")

    ok, output = run_pyright(repo_root=str(tmp_path), intent=intent, config=config)
    assert ok is True
    assert "ok" in output
    assert (tmp_path / ".governor" / "pyrightconfig.json").exists()
