from __future__ import annotations

import subprocess
from pathlib import Path

from governor.config import load_config
from governor.diagnostics.engine import DiagnosticsContext, collect_diagnostics
from governor.diff import compute_diff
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
      select: ["F"]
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
      min_lines: 4
      severity: "warn"
    duplicate_functions:
      min_lines: 4
      severity: "warn"
    duplicate_folders:
      min_files: 2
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


def _git(cwd: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=True,
    )
    return proc.stdout.strip()


def test_diagnostics_new_only(tmp_path: Path) -> None:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.email", "test@example.com")
    _git(tmp_path, "config", "user.name", "Test User")

    (tmp_path / "governor.intent.yaml").write_text(CONFIG_TEXT, encoding="utf-8")

    file_path = tmp_path / "mod.py"
    file_path.write_text("import os\n\nvalue = 1\n", encoding="utf-8")
    _git(tmp_path, "add", "mod.py", "governor.intent.yaml")
    _git(tmp_path, "commit", "-m", "base")
    base = _git(tmp_path, "rev-parse", "HEAD")

    file_path.write_text("import os\nimport sys\n\nvalue = 2\n", encoding="utf-8")
    _git(tmp_path, "add", "mod.py")
    _git(tmp_path, "commit", "-m", "head")
    head = _git(tmp_path, "rev-parse", "HEAD")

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
    codes = [diag.code for diag in diagnostics]
    assert any(code.startswith("GOV_RUFF_F401") or code.startswith("GOV_RUFF_") for code in codes)
    # Ensure only one unused import diagnostic remains (for sys)
    assert len(codes) == 1
