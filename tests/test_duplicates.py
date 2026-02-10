"""Diagnostics tests for duplication detection."""

from __future__ import annotations

from pathlib import Path

from governor.config import load_config
from governor.diagnostics.engine import DiagnosticsContext, collect_diagnostics
from governor.diff import compute_diff
from governor.intent import resolve_intent
from tests.helpers import run_git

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
  noop:
    kind: "shell"
    cmd: "true"

diagnostics_profiles:
  default:
    new_only: true
    fatal_severity: "none"
    diff_scope:
      changed_files_only: true
    ruff:
      select: ["F401"]
      ignore: []
      severity: "warn"
      code_severity: {}
    complexity:
      warn: 10
      error: 15
      function_length_warn: 60
      function_length_error: 90
      file_length_warn: 400
      file_length_error: 800
    duplication:
      min_lines: 4
      max_occurrences: 1
      severity: "warn"
    duplicate_files:
      min_lines: 1
      severity: "warn"
    duplicate_functions:
      min_lines: 2
      severity: "warn"
    duplicate_folders:
      min_files: 1
      severity: "warn"
    public_api:
      docstring: "warn"
      type_hints: "warn"
      require_tests: "warn"
    junk_markers:
      todo: "warn"
      debug_print: "warn"
      commented_code: "warn"
      broad_exception: "warn"
    suppression:
      require_justification: true
      justification_token: "justification:"
      severity: "warn"
    architecture:
      contract_file: ""
      severity: "warn"
    risk:
      churn_file_warn: 200
      churn_file_error: 400
      spread_warn: 15
      spread_error: 30
      entropy_warn: 1.3
      entropy_error: 2.2
      severity: "warn"
    refactor:
      enable: false
      severity: "info"
    hotspots: []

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


def _collect(tmp_path: Path, base: str, head: str):
    config = load_config(str(tmp_path / "governor.intent.yaml"))
    intent = resolve_intent(config, "test")
    diff = compute_diff(base, head, repo_root=str(tmp_path))
    diagnostics, _summary, _risk, _refactor = collect_diagnostics(
        DiagnosticsContext(
            repo_root=str(tmp_path),
            base_sha=base,
            head_sha=head,
            diff=diff,
            config=config,
            intent=intent,
        )
    )
    return [diag.code for diag in diagnostics]


def _init_repo(tmp_path: Path) -> None:
    run_git(tmp_path, "init")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")
    (tmp_path / "governor.intent.yaml").write_text(CONFIG_TEXT, encoding="utf-8")


def test_duplicate_file_detected(tmp_path: Path) -> None:
    """Detect duplicate file contents."""
    _init_repo(tmp_path)
    (tmp_path / "a.txt").write_text("same content\n", encoding="utf-8")
    run_git(tmp_path, "add", "a.txt", "governor.intent.yaml")
    run_git(tmp_path, "commit", "-m", "base")
    base = run_git(tmp_path, "rev-parse", "HEAD")

    (tmp_path / "b.txt").write_text("same content\n", encoding="utf-8")
    run_git(tmp_path, "add", "b.txt")
    run_git(tmp_path, "commit", "-m", "head")
    head = run_git(tmp_path, "rev-parse", "HEAD")

    codes = _collect(tmp_path, base, head)
    assert "GOV_DUPLICATE_FILE" in codes


def test_duplicate_function_detected(tmp_path: Path) -> None:
    """Detect duplicate function bodies."""
    _init_repo(tmp_path)
    (tmp_path / "mod.py").write_text(
        "def alpha():\n    return 1\n\n\ndef beta():\n    return 2\n",
        encoding="utf-8",
    )
    run_git(tmp_path, "add", "mod.py", "governor.intent.yaml")
    run_git(tmp_path, "commit", "-m", "base")
    base = run_git(tmp_path, "rev-parse", "HEAD")

    (tmp_path / "mod.py").write_text(
        "def alpha():\n    return 1\n\n\ndef beta():\n    return 1\n",
        encoding="utf-8",
    )
    run_git(tmp_path, "add", "mod.py")
    run_git(tmp_path, "commit", "-m", "head")
    head = run_git(tmp_path, "rev-parse", "HEAD")

    codes = _collect(tmp_path, base, head)
    assert "GOV_DUPLICATE_FUNCTION" in codes


def test_duplicate_folder_detected(tmp_path: Path) -> None:
    """Detect duplicate folder contents."""
    _init_repo(tmp_path)
    (tmp_path / "dir_a").mkdir()
    (tmp_path / "dir_a" / "sample.txt").write_text("payload\n", encoding="utf-8")
    run_git(tmp_path, "add", "dir_a", "governor.intent.yaml")
    run_git(tmp_path, "commit", "-m", "base")
    base = run_git(tmp_path, "rev-parse", "HEAD")

    (tmp_path / "dir_b").mkdir()
    (tmp_path / "dir_b" / "sample.txt").write_text("payload\n", encoding="utf-8")
    run_git(tmp_path, "add", "dir_b")
    run_git(tmp_path, "commit", "-m", "head")
    head = run_git(tmp_path, "rev-parse", "HEAD")

    codes = _collect(tmp_path, base, head)
    assert "GOV_DUPLICATE_FOLDER" in codes
