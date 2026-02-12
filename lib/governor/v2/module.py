"""YAML module definitions for Governor v2."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from governor.v2.fs import V2Error, atomic_write_text

MODULE_SCHEMA_VERSION = 1
PROFILE_ORDER = ["minimal", "default", "strict"]
SEVERITY_RANK = {"none": 0, "info": 1, "warn": 2, "error": 3}
PYRIGHT_MODE_RANK = {"basic": 0, "standard": 1, "strict": 2}
COVERAGE_MODE_RANK = {"off": 0, "min": 1, "no_decrease": 2}


class ModuleValidationError(V2Error):
    """Raised when module YAML is invalid."""


@dataclass(frozen=True)
class GateDefinition:
    """Gate entry from module YAML."""

    gate_id: str
    kind: str
    command: list[str]
    runner: str | None
    structured_output: dict[str, Any]
    pass_when: dict[str, Any]


@dataclass(frozen=True)
class DiagnosticDefinition:
    """Diagnostic entry from module YAML."""

    diagnostic_id: str
    collector: str
    mode: str
    profiles: list[str]


@dataclass(frozen=True)
class ModuleDefinition:
    """Resolved module schema."""

    schema_version: int
    module_name: str
    gates: dict[str, GateDefinition]
    diagnostics: list[DiagnosticDefinition]
    diagnostics_profiles: dict[str, dict[str, Any]] = field(default_factory=dict)


def default_python_diagnostics_profiles() -> dict[str, dict[str, Any]]:
    """Return default diagnostics profile settings for python module."""
    return {
        "minimal": {
            "new_only": False,
            "fatal_severity": "none",
            "diff_scope": {"changed_files_only": True},
            "ruff": {
                "select": ["SIM", "C4", "B", "UP", "PERF", "D"],
                "ignore": [],
                "severity": "warn",
                "code_severity": {},
            },
            "complexity": {
                "warn": 12,
                "error": 18,
                "function_length_warn": 80,
                "function_length_error": 120,
                "file_length_warn": 600,
                "file_length_error": 1000,
            },
            "duplication": {"min_lines": 6, "max_occurrences": 1, "severity": "warn"},
            "duplicate_files": {"min_lines": 6, "severity": "warn"},
            "duplicate_functions": {"min_lines": 6, "severity": "warn"},
            "duplicate_folders": {"min_files": 2, "severity": "warn"},
            "public_api": {
                "docstring": "warn",
                "type_hints": "warn",
                "require_tests": "warn",
            },
            "junk_markers": {
                "todo": "warn",
                "debug_print": "warn",
                "commented_code": "warn",
                "broad_exception": "warn",
            },
            "suppression": {
                "require_justification": True,
                "justification_token": "justification:",
                "severity": "warn",
            },
            "architecture": {
                "severity": "warn",
                "rules": [
                    {
                        "id": "core_no_tests_import",
                        "description": "Governor core must not import test modules",
                        "sources": ["lib/governor/**"],
                        "forbid_imports": ["tests", "pytest"],
                    }
                ],
            },
            "risk": {
                "churn_file_warn": 300,
                "churn_file_error": 600,
                "spread_warn": 20,
                "spread_error": 35,
                "dir_spread_warn": 8,
                "dir_spread_error": 15,
                "entropy_warn": 1.5,
                "entropy_error": 2.5,
                "severity": "warn",
            },
            "refactor": {"enable": True, "severity": "info"},
            "hotspots": ["lib/governor/**"],
            "limits": {"per_category": 5},
            "coverage": {"mode": "min", "threshold": 35, "include": ["lib", "tests"]},
            "pyright": {"mode": "basic", "include": ["lib"]},
        },
        "default": {
            "new_only": True,
            "fatal_severity": "error",
            "diff_scope": {"changed_files_only": True},
            "ruff": {
                "select": ["SIM", "C4", "B", "UP", "PERF", "D"],
                "ignore": [],
                "severity": "warn",
                "code_severity": {},
            },
            "complexity": {
                "warn": 10,
                "error": 15,
                "function_length_warn": 60,
                "function_length_error": 90,
                "file_length_warn": 400,
                "file_length_error": 800,
            },
            "duplication": {"min_lines": 4, "max_occurrences": 1, "severity": "warn"},
            "duplicate_files": {"min_lines": 4, "severity": "warn"},
            "duplicate_functions": {"min_lines": 4, "severity": "warn"},
            "duplicate_folders": {"min_files": 2, "severity": "warn"},
            "public_api": {
                "docstring": "warn",
                "type_hints": "warn",
                "require_tests": "warn",
            },
            "junk_markers": {
                "todo": "warn",
                "debug_print": "warn",
                "commented_code": "warn",
                "broad_exception": "warn",
            },
            "suppression": {
                "require_justification": True,
                "justification_token": "justification:",
                "severity": "warn",
            },
            "architecture": {
                "severity": "warn",
                "rules": [
                    {
                        "id": "core_no_tests_import",
                        "description": "Governor core must not import test modules",
                        "sources": ["lib/governor/**"],
                        "forbid_imports": ["tests", "pytest"],
                    }
                ],
            },
            "risk": {
                "churn_file_warn": 200,
                "churn_file_error": 400,
                "spread_warn": 15,
                "spread_error": 30,
                "dir_spread_warn": 6,
                "dir_spread_error": 12,
                "entropy_warn": 1.3,
                "entropy_error": 2.2,
                "severity": "warn",
            },
            "refactor": {"enable": True, "severity": "info"},
            "hotspots": ["lib/governor/**"],
            "limits": {"per_category": 10},
            "coverage": {"mode": "min", "threshold": 45, "include": ["lib", "tests"]},
            "pyright": {"mode": "standard", "include": ["lib"]},
        },
        "strict": {
            "new_only": True,
            "fatal_severity": "error",
            "diff_scope": {"changed_files_only": True},
            "ruff": {
                "select": ["SIM", "C4", "B", "UP", "PERF", "D"],
                "ignore": [],
                "severity": "warn",
                "code_severity": {},
            },
            "complexity": {
                "warn": 8,
                "error": 12,
                "function_length_warn": 50,
                "function_length_error": 80,
                "file_length_warn": 250,
                "file_length_error": 600,
            },
            "duplication": {"min_lines": 4, "max_occurrences": 1, "severity": "warn"},
            "duplicate_files": {"min_lines": 4, "severity": "error"},
            "duplicate_functions": {"min_lines": 4, "severity": "error"},
            "duplicate_folders": {"min_files": 2, "severity": "error"},
            "public_api": {
                "docstring": "error",
                "type_hints": "warn",
                "require_tests": "warn",
            },
            "junk_markers": {
                "todo": "warn",
                "debug_print": "warn",
                "commented_code": "warn",
                "broad_exception": "warn",
            },
            "suppression": {
                "require_justification": True,
                "justification_token": "justification:",
                "severity": "warn",
            },
            "architecture": {
                "severity": "error",
                "rules": [
                    {
                        "id": "core_no_tests_import",
                        "description": "Governor core must not import test modules",
                        "sources": ["lib/governor/**"],
                        "forbid_imports": ["tests", "pytest"],
                    }
                ],
            },
            "risk": {
                "churn_file_warn": 150,
                "churn_file_error": 300,
                "spread_warn": 10,
                "spread_error": 20,
                "dir_spread_warn": 4,
                "dir_spread_error": 8,
                "entropy_warn": 1.1,
                "entropy_error": 1.8,
                "severity": "warn",
            },
            "refactor": {"enable": True, "severity": "info"},
            "hotspots": ["lib/governor/**"],
            "limits": {"per_category": 20},
            "coverage": {"mode": "min", "threshold": 55, "include": ["lib", "tests"]},
            "pyright": {"mode": "strict", "include": ["lib"]},
        },
    }


def _fallback_profiles(module_name: str) -> dict[str, dict[str, Any]]:
    if module_name == "python":
        return default_python_diagnostics_profiles()
    return {
        "default": {
            "new_only": True,
            "fatal_severity": "none",
            "diff_scope": {"changed_files_only": True},
            "limits": {"per_category": 10},
        }
    }


def default_python_module_yaml() -> str:
    """Return the default Python module YAML definition."""
    payload = {
        "schema_version": MODULE_SCHEMA_VERSION,
        "module_name": "python",
        "gates": [
            {
                "id": "budgets",
                "kind": "python",
                "runner": "budget",
                "command": [],
                "structured_output": {"format": "json", "source": "inline"},
            },
            {
                "id": "ruff",
                "kind": "shell",
                "command": ["ruff", "check", "--output-format", "json", "{python_targets}"],
                "structured_output": {"format": "json", "source": "stdout"},
                "pass_when": {
                    "expression": "length(@) == `0`",
                    "missing": "false",
                },
            },
            {
                "id": "pyright",
                "kind": "shell",
                "command": ["pyright", "--outputjson", "{pyright_targets}"],
                "structured_output": {"format": "json", "source": "stdout"},
                "pass_when": {
                    "expression": "summary.errorCount == `0`",
                    "missing": "error",
                },
            },
            {
                "id": "pytest",
                "kind": "shell",
                "command": [
                    "pytest",
                    "-q",
                    "--junitxml",
                    "{run_dir}/pytest.junit.xml",
                    "{coverage_include_args}",
                    "--cov-report=json:{run_dir}/coverage.json",
                ],
                "structured_output": {
                    "format": "junit",
                    "source": "file",
                    "path": "{run_dir}/pytest.junit.xml",
                },
                "pass_when": {
                    "expression": "tests.failures == `0` && tests.errors == `0`",
                    "missing": "error",
                },
            },
            {
                "id": "coverage",
                "kind": "python",
                "runner": "coverage",
                "command": [],
                "structured_output": {"format": "json", "source": "inline"},
                "pass_when": {
                    "expression": "passed == `true`",
                    "missing": "error",
                },
            },
        ],
        "diagnostics": [
            {"id": "ruff", "collector": "ruff", "mode": "dual"},
            {"id": "complexity", "collector": "complexity", "mode": "dual"},
            {"id": "architecture", "collector": "architecture", "mode": "dual"},
            {"id": "public_api", "collector": "public_api", "mode": "dual"},
            {"id": "junk", "collector": "junk", "mode": "dual"},
            {"id": "duplication", "collector": "duplication", "mode": "single_with_base"},
            {
                "id": "duplicate_functions",
                "collector": "duplicate_functions",
                "mode": "single_with_base",
            },
            {
                "id": "duplicate_files",
                "collector": "duplicate_files",
                "mode": "single_with_base",
            },
            {
                "id": "duplicate_folders",
                "collector": "duplicate_folders",
                "mode": "single_with_base",
            },
            {"id": "suppressions", "collector": "suppressions", "mode": "dual_requires_ruff"},
            {"id": "risk", "collector": "risk", "mode": "risk"},
            {"id": "refactor", "collector": "refactor", "mode": "refactor"},
        ],
        "diagnostics_profiles": default_python_diagnostics_profiles(),
    }
    return yaml.safe_dump(payload, sort_keys=False)


def ensure_default_module(path: Path) -> None:
    """Create the default Python module YAML if missing."""
    if path.exists():
        return
    atomic_write_text(path, default_python_module_yaml())


def _as_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ModuleValidationError(f"{label} must be a mapping")
    return value


def _as_list(value: Any, label: str) -> list[Any]:
    if not isinstance(value, list):
        raise ModuleValidationError(f"{label} must be a list")
    return value


def _parse_gate(raw: dict[str, Any]) -> GateDefinition:
    gate_id = str(raw.get("id") or "").strip()
    if not gate_id:
        raise ModuleValidationError("module gate missing id")
    kind = str(raw.get("kind") or "").strip()
    if kind not in {"shell", "python"}:
        raise ModuleValidationError(f"gate '{gate_id}' has invalid kind '{kind}'")
    command_raw = raw.get("command") or []
    if not isinstance(command_raw, list):
        raise ModuleValidationError(f"gate '{gate_id}' command must be a list")
    command = [str(item) for item in command_raw]
    runner = str(raw.get("runner")) if raw.get("runner") else None
    structured_output = _as_mapping(
        raw.get("structured_output") or {}, f"gate {gate_id}.structured_output"
    )
    pass_when = _as_mapping(raw.get("pass_when") or {}, f"gate {gate_id}.pass_when")
    return GateDefinition(
        gate_id=gate_id,
        kind=kind,
        command=command,
        runner=runner,
        structured_output=structured_output,
        pass_when=pass_when,
    )


def _parse_diagnostic(raw: dict[str, Any]) -> DiagnosticDefinition:
    diag_id = str(raw.get("id") or "").strip()
    if not diag_id:
        raise ModuleValidationError("module diagnostic missing id")
    collector = str(raw.get("collector") or "").strip()
    if not collector:
        raise ModuleValidationError(f"diagnostic '{diag_id}' missing collector")
    mode = str(raw.get("mode") or "dual")
    profiles = raw.get("profiles") or ["minimal", "default", "strict"]
    if not isinstance(profiles, list):
        raise ModuleValidationError(f"diagnostic '{diag_id}' profiles must be a list")
    return DiagnosticDefinition(
        diagnostic_id=diag_id,
        collector=collector,
        mode=mode,
        profiles=[str(item) for item in profiles],
    )


def _parse_profiles(raw: Any, module_name: str) -> dict[str, dict[str, Any]]:
    if raw is None:
        return _fallback_profiles(module_name)
    if not isinstance(raw, dict) or not raw:
        raise ModuleValidationError("diagnostics_profiles must be a non-empty mapping")

    profiles: dict[str, dict[str, Any]] = {}
    for name, value in sorted(raw.items()):
        if not isinstance(value, dict):
            raise ModuleValidationError(f"diagnostics_profiles.{name} must be a mapping")
        profiles[str(name)] = copy.deepcopy(value)
    return profiles


def _nested(profile: dict[str, Any], *keys: str) -> Any:
    current: Any = profile
    for key in keys:
        if not isinstance(current, dict):
            return None
        current = current.get(key)
    return current


def _number(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _require_monotonic_non_decreasing(
    *,
    profiles: dict[str, dict[str, Any]],
    path: tuple[str, ...],
    rank: dict[str, int] | None = None,
) -> None:
    values = [_nested(profiles[name], *path) for name in PROFILE_ORDER]
    if any(value is None for value in values):
        return

    if rank is not None:
        labels = [str(value) for value in values]
        if any(label not in rank for label in labels):
            raise ModuleValidationError(f"Unsupported value for {'.'.join(path)}: {labels}")
        normalized = [rank[label] for label in labels]
    else:
        normalized = [_number(value) for value in values]
        if any(value is None for value in normalized):
            raise ModuleValidationError(f"{'.'.join(path)} must be numeric across profiles")

    assert normalized[0] is not None
    assert normalized[1] is not None
    assert normalized[2] is not None
    if not (normalized[0] <= normalized[1] <= normalized[2]):
        raise ModuleValidationError(
            f"Non-monotonic profile values for {'.'.join(path)} "
            f"(minimal/default/strict={values})"
        )


def _require_monotonic_non_increasing(
    *,
    profiles: dict[str, dict[str, Any]],
    path: tuple[str, ...],
) -> None:
    values = [_nested(profiles[name], *path) for name in PROFILE_ORDER]
    if any(value is None for value in values):
        return
    normalized = [_number(value) for value in values]
    if any(value is None for value in normalized):
        raise ModuleValidationError(f"{'.'.join(path)} must be numeric across profiles")

    assert normalized[0] is not None
    assert normalized[1] is not None
    assert normalized[2] is not None
    if not (normalized[0] >= normalized[1] >= normalized[2]):
        raise ModuleValidationError(
            f"Non-monotonic profile values for {'.'.join(path)} "
            f"(minimal/default/strict={values})"
        )


def _validate_python_profile_monotonicity(profiles: dict[str, dict[str, Any]]) -> None:
    if not all(name in profiles for name in PROFILE_ORDER):
        return

    severity_paths = [
        ("fatal_severity",),
        ("duplication", "severity"),
        ("duplicate_files", "severity"),
        ("duplicate_functions", "severity"),
        ("duplicate_folders", "severity"),
        ("public_api", "docstring"),
        ("public_api", "type_hints"),
        ("public_api", "require_tests"),
        ("junk_markers", "todo"),
        ("junk_markers", "debug_print"),
        ("junk_markers", "commented_code"),
        ("junk_markers", "broad_exception"),
        ("suppression", "severity"),
        ("architecture", "severity"),
        ("risk", "severity"),
    ]
    for path in severity_paths:
        _require_monotonic_non_decreasing(
            profiles=profiles,
            path=path,
            rank=SEVERITY_RANK,
        )

    decreasing_paths = [
        ("complexity", "warn"),
        ("complexity", "error"),
        ("complexity", "function_length_warn"),
        ("complexity", "function_length_error"),
        ("complexity", "file_length_warn"),
        ("complexity", "file_length_error"),
        ("duplication", "min_lines"),
        ("duplicate_files", "min_lines"),
        ("duplicate_functions", "min_lines"),
        ("duplicate_folders", "min_files"),
        ("risk", "churn_file_warn"),
        ("risk", "churn_file_error"),
        ("risk", "spread_warn"),
        ("risk", "spread_error"),
        ("risk", "dir_spread_warn"),
        ("risk", "dir_spread_error"),
        ("risk", "entropy_warn"),
        ("risk", "entropy_error"),
    ]
    for path in decreasing_paths:
        _require_monotonic_non_increasing(profiles=profiles, path=path)

    _require_monotonic_non_decreasing(
        profiles=profiles,
        path=("limits", "per_category"),
    )
    _require_monotonic_non_decreasing(
        profiles=profiles,
        path=("pyright", "mode"),
        rank=PYRIGHT_MODE_RANK,
    )
    _require_monotonic_non_decreasing(
        profiles=profiles,
        path=("coverage", "mode"),
        rank=COVERAGE_MODE_RANK,
    )

    coverage_modes = [
        str(_nested(profiles[name], "coverage", "mode") or "") for name in PROFILE_ORDER
    ]
    if all(mode == "min" for mode in coverage_modes):
        _require_monotonic_non_decreasing(
            profiles=profiles,
            path=("coverage", "threshold"),
        )
    if all(mode == "no_decrease" for mode in coverage_modes):
        _require_monotonic_non_increasing(
            profiles=profiles,
            path=("coverage", "allow_drop"),
        )


def _validate_profile_monotonicity(
    module_name: str,
    profiles: dict[str, dict[str, Any]],
) -> None:
    if module_name == "python":
        _validate_python_profile_monotonicity(profiles)


def load_module(path: Path) -> ModuleDefinition:
    """Load and validate module YAML."""
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    data = _as_mapping(raw, f"module file {path}")
    version = int(data.get("schema_version", 0))
    if version != MODULE_SCHEMA_VERSION:
        raise ModuleValidationError(f"Unsupported module schema_version: {version}")
    module_name = str(data.get("module_name") or "").strip()
    if not module_name:
        raise ModuleValidationError("module_name is required")

    gates_raw = _as_list(data.get("gates") or [], "gates")
    diagnostics_raw = _as_list(data.get("diagnostics") or [], "diagnostics")

    gates: dict[str, GateDefinition] = {}
    for entry in gates_raw:
        parsed = _parse_gate(_as_mapping(entry, "gate entry"))
        gates[parsed.gate_id] = parsed

    diagnostics = [
        _parse_diagnostic(_as_mapping(entry, "diagnostic entry")) for entry in diagnostics_raw
    ]

    profiles = _parse_profiles(data.get("diagnostics_profiles"), module_name)
    _validate_profile_monotonicity(module_name, profiles)

    return ModuleDefinition(
        schema_version=version,
        module_name=module_name,
        gates=gates,
        diagnostics=diagnostics,
        diagnostics_profiles=profiles,
    )
