"""Tests for module YAML wiring and v2 diagnostics profile behavior."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from governor.diagnostics.model import Diagnostic
from governor.diff import compute_diff
from governor.v2.diagnostics import collect_diagnostics, diagnostics_fatal
from governor.v2.module import (
    DiagnosticDefinition,
    GateDefinition,
    ModuleDefinition,
    ModuleValidationError,
    default_python_diagnostics_profiles,
    load_module,
)
from governor.v2.run import _run_gates
from tests.helpers import run_git


def test_module_yaml_parsing_and_gate_wiring_with_mocked_subprocess(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Module gate wiring should execute and expose expanded command metadata."""
    module_path = tmp_path / "module.yaml"
    module_path.write_text(
        """
schema_version: 1
module_name: python
gates:
  - id: ruff
    kind: shell
    command: [ruff, check, --output-format, json, '{targets}']
    structured_output:
      format: json
      source: stdout
    pass_when:
      expression: length(@) == `0`
      missing: false
diagnostics: []
""".strip()
        + "\n",
        encoding="utf-8",
    )

    module = load_module(module_path)

    class FakeProcess:
        returncode = 0
        stdout = "[]"
        stderr = ""

    def fake_run(*_args, **_kwargs):
        return FakeProcess()

    monkeypatch.setattr("governor.v2.run.subprocess.run", fake_run)

    results, metadata, _raw = _run_gates(
        module=module,
        gate_order=["ruff"],
        repo_root=tmp_path,
        targets=["src"],
        python_targets=["src/example.py"],
        run_dir=tmp_path,
        policy={
            "max_files_changed": 10,
            "max_lines_added": 10,
            "max_lines_deleted": 10,
            "path_allowed": [],
            "path_forbidden": [],
        },
        diff=SimpleNamespace(changed_files=[], total_added=0, total_removed=0),
    )

    assert results[0].status == "pass"
    assert metadata["ruff"]["cmd"][-1] == "src"


def _bundle_for_profile(
    *,
    module: ModuleDefinition,
    repo_root: Path,
    diff,
    base_sha: str,
    head_sha: str,
    profile: str,
):
    return collect_diagnostics(
        module=module,
        repo_root=str(repo_root),
        diff=diff,
        base_sha=base_sha,
        head_sha=head_sha,
        include_globs=["pkg/**"],
        exclude_globs=[],
        diagnostics_profile=profile,
        top_n_per_category=10,
    )


def test_diagnostics_profile_selection_and_legacy_diagnostic_codes(tmp_path: Path) -> None:
    """Strict profile should emit migrated legacy codes while default/minimal stay quieter."""
    run_git(tmp_path, "init")
    run_git(tmp_path, "config", "user.email", "test@example.com")
    run_git(tmp_path, "config", "user.name", "Test User")

    file_path = tmp_path / "pkg" / "mod.py"
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("def f():\n    return 1\n", encoding="utf-8")
    run_git(tmp_path, "add", "pkg/mod.py")
    run_git(tmp_path, "commit", "-m", "base")
    base_sha = run_git(tmp_path, "rev-parse", "HEAD")

    long_file = "\n".join(["x = 1" for _ in range(350)]) + "\n"
    file_path.write_text(long_file, encoding="utf-8")
    run_git(tmp_path, "add", "pkg/mod.py")
    run_git(tmp_path, "commit", "-m", "head")
    head_sha = run_git(tmp_path, "rev-parse", "HEAD")

    diff = compute_diff(base_sha, head_sha, repo_root=str(tmp_path))
    module = ModuleDefinition(
        schema_version=1,
        module_name="python",
        gates={
            "budgets": GateDefinition(
                gate_id="budgets",
                kind="python",
                command=[],
                runner="budget",
                structured_output={},
                pass_when={},
            )
        },
        diagnostics=[
            DiagnosticDefinition(
                diagnostic_id="complexity",
                collector="complexity",
                mode="dual",
                profiles=["minimal", "default", "strict"],
            )
        ],
        diagnostics_profiles=default_python_diagnostics_profiles(),
    )

    default_bundle = _bundle_for_profile(
        module=module,
        repo_root=tmp_path,
        diff=diff,
        base_sha=base_sha,
        head_sha=head_sha,
        profile="default",
    )

    strict_bundle = _bundle_for_profile(
        module=module,
        repo_root=tmp_path,
        diff=diff,
        base_sha=base_sha,
        head_sha=head_sha,
        profile="strict",
    )

    minimal_bundle = _bundle_for_profile(
        module=module,
        repo_root=tmp_path,
        diff=diff,
        base_sha=base_sha,
        head_sha=head_sha,
        profile="minimal",
    )

    default_codes = {diag.code for diag in default_bundle.diagnostics}
    strict_codes = {diag.code for diag in strict_bundle.diagnostics}
    minimal_codes = {diag.code for diag in minimal_bundle.diagnostics}

    assert "GOV_FILE_LENGTH" not in default_codes
    assert "GOV_FILE_LENGTH" not in minimal_codes
    assert "GOV_FILE_LENGTH" in strict_codes


def test_default_profile_now_fails_on_error_severity() -> None:
    """Default profile should fail run decision when error diagnostics exist."""
    module = ModuleDefinition(
        schema_version=1,
        module_name="python",
        gates={},
        diagnostics=[],
        diagnostics_profiles=default_python_diagnostics_profiles(),
    )
    assert diagnostics_fatal(
        [Diagnostic(code="X", severity="error", category="c", message="m", fix="f")],
        module=module,
        diagnostics_profile="default",
        fatal_categories=[],
        fatal_codes=[],
    )


def test_python_profile_monotonicity_validation_rejects_invalid_thresholds(
    tmp_path: Path,
) -> None:
    """Module load should reject non-monotonic minimal/default/strict profile values."""
    module_path = tmp_path / "bad-module.yaml"
    module_path.write_text(
        """
schema_version: 1
module_name: python
gates: []
diagnostics: []
diagnostics_profiles:
  minimal:
    fatal_severity: none
    complexity:
      warn: 10
  default:
    fatal_severity: error
    complexity:
      warn: 9
  strict:
    fatal_severity: error
    complexity:
      warn: 11
""".strip()
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ModuleValidationError, match="Non-monotonic profile values"):
        load_module(module_path)


def test_pyright_and_coverage_gates_execute_from_profile_settings(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Pyright and coverage gates should run deterministically using active profile settings."""
    module = ModuleDefinition(
        schema_version=1,
        module_name="python",
        gates={
            "pyright": GateDefinition(
                gate_id="pyright",
                kind="shell",
                command=["pyright", "--outputjson", "{pyright_targets}"],
                runner=None,
                structured_output={"format": "json", "source": "stdout"},
                pass_when={"expression": "summary.errorCount == `0`", "missing": "error"},
            ),
            "coverage": GateDefinition(
                gate_id="coverage",
                kind="python",
                command=[],
                runner="coverage",
                structured_output={"format": "json", "source": "inline"},
                pass_when={"expression": "passed == `true`", "missing": "error"},
            ),
        },
        diagnostics=[],
        diagnostics_profiles=default_python_diagnostics_profiles(),
    )

    class FakeProcess:
        returncode = 0
        stdout = json.dumps({"summary": {"errorCount": 0, "warningCount": 0}})
        stderr = ""

    def fake_run(*_args, **_kwargs):
        return FakeProcess()

    monkeypatch.setattr("governor.v2.run.subprocess.run", fake_run)
    (tmp_path / "lib").mkdir(exist_ok=True)
    (tmp_path / "coverage.json").write_text(
        json.dumps({"totals": {"percent_covered": 86.0}}),
        encoding="utf-8",
    )

    results, metadata, _raw = _run_gates(
        module=module,
        gate_order=["pyright", "coverage"],
        repo_root=tmp_path,
        targets=["lib"],
        python_targets=["lib/example.py"],
        run_dir=tmp_path,
        policy={
            "max_files_changed": 10,
            "max_lines_added": 10,
            "max_lines_deleted": 10,
            "path_allowed": [],
            "path_forbidden": [],
        },
        diff=SimpleNamespace(changed_files=[], total_added=0, total_removed=0),
        profile_settings={
            "pyright": {"mode": "strict", "include": ["lib"]},
            "coverage": {"mode": "min", "threshold": 80},
        },
    )

    assert [item.gate_id for item in results] == ["pyright", "coverage"]
    assert all(item.status == "pass" for item in results)
    assert metadata["pyright"]["cmd"][-1] == "lib"
    assert float(metadata["coverage"]["structured"]["percent"]) == 86.0


def test_coverage_no_decrease_mode_uses_baseline_coverage(
    tmp_path: Path,
) -> None:
    """Coverage gate should enforce no_decrease against explicit baseline coverage percent."""
    module = ModuleDefinition(
        schema_version=1,
        module_name="python",
        gates={
            "coverage": GateDefinition(
                gate_id="coverage",
                kind="python",
                command=[],
                runner="coverage",
                structured_output={"format": "json", "source": "inline"},
                pass_when={"expression": "passed == `true`", "missing": "error"},
            )
        },
        diagnostics=[],
        diagnostics_profiles=default_python_diagnostics_profiles(),
    )
    (tmp_path / "coverage.json").write_text(
        json.dumps({"totals": {"percent_covered": 70.0}}),
        encoding="utf-8",
    )

    failed_results, _failed_meta, _failed_raw = _run_gates(
        module=module,
        gate_order=["coverage"],
        repo_root=tmp_path,
        targets=["lib"],
        python_targets=[],
        run_dir=tmp_path,
        policy={
            "max_files_changed": 10,
            "max_lines_added": 10,
            "max_lines_deleted": 10,
            "path_allowed": [],
            "path_forbidden": [],
        },
        diff=SimpleNamespace(changed_files=[], total_added=0, total_removed=0),
        profile_settings={"coverage": {"mode": "no_decrease", "allow_drop": 2.0}},
        baseline_coverage_percent=75.0,
    )
    assert failed_results[0].status == "fail"

    passed_results, _passed_meta, _passed_raw = _run_gates(
        module=module,
        gate_order=["coverage"],
        repo_root=tmp_path,
        targets=["lib"],
        python_targets=[],
        run_dir=tmp_path,
        policy={
            "max_files_changed": 10,
            "max_lines_added": 10,
            "max_lines_deleted": 10,
            "path_allowed": [],
            "path_forbidden": [],
        },
        diff=SimpleNamespace(changed_files=[], total_added=0, total_removed=0),
        profile_settings={"coverage": {"mode": "no_decrease", "allow_drop": 2.0}},
        baseline_coverage_percent=71.0,
    )
    assert passed_results[0].status == "pass"
