"""Config schema management for Governor v2."""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import yaml

from governor.v2.fs import V2Error, atomic_write_json, read_json

CONFIG_SCHEMA_VERSION = 3
LEGACY_CONFIG_SCHEMA_VERSION = 2
LEGACY_INTENT_SCHEMA_VERSION = 2
DEFAULT_CONFIG_PATH = Path(".governor") / "config.json"
DEFAULT_INTENT_PATH = Path("governor.intent.yaml")
DEFAULT_MODULE_PATH = Path("modules") / "python.yaml"
DEFAULT_GATE_ORDER = ["budgets", "ruff", "pyright", "pytest", "coverage"]
LEGACY_GATE_ORDER = ["budgets", "ruff", "pytest"]


class ConfigValidationError(V2Error):
    """Raised when v2 config is invalid."""


def default_config() -> dict[str, Any]:
    """Return the default v2 JSON config payload."""
    return {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "include_globs": ["**/*.py", "**/*.md", "**/*.yaml", "**/*.yml", "**/*.toml"],
        "exclude_globs": [".git/**", ".governor/**", ".venv/**", "__pycache__/**"],
        "max_files_changed": 200,
        "max_lines_added": 5000,
        "max_lines_deleted": 5000,
        "path_allowed": [],
        "path_forbidden": [],
        "module_name": "python",
        "module_path": str(DEFAULT_MODULE_PATH),
        "gate_order": list(DEFAULT_GATE_ORDER),
        "diagnostics_profile": "default",
        "fatal_categories": [],
        "fatal_codes": [],
        "top_n_per_category": 10,
    }


def _legacy_default_config_v2() -> dict[str, Any]:
    return {
        "schema_version": LEGACY_CONFIG_SCHEMA_VERSION,
        "include_globs": ["**/*.py", "**/*.md", "**/*.yaml", "**/*.yml", "**/*.toml"],
        "exclude_globs": [".git/**", ".governor/**", ".venv/**", "__pycache__/**"],
        "max_files_changed": 200,
        "max_lines_added": 5000,
        "max_lines_deleted": 5000,
        "module_name": "python",
        "module_path": str(DEFAULT_MODULE_PATH),
        "diagnostics_profile": "default",
        "top_n_per_category": 10,
    }


def _require_keys(data: dict[str, Any], keys: list[str], label: str) -> None:
    missing = [key for key in keys if key not in data]
    if missing:
        raise ConfigValidationError(f"{label} missing required keys: {', '.join(missing)}")


def _ensure_list(value: Any, label: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigValidationError(f"{label} must be a list")
    return [str(item) for item in value]


def _ensure_int(value: Any, label: str) -> int:
    try:
        return int(value)
    except Exception as exc:
        raise ConfigValidationError(f"{label} must be an integer") from exc


def validate_config(payload: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize `.governor/config.json`."""
    _require_keys(
        payload,
        [
            "schema_version",
            "include_globs",
            "exclude_globs",
            "max_files_changed",
            "max_lines_added",
            "max_lines_deleted",
            "path_allowed",
            "path_forbidden",
            "module_name",
            "module_path",
            "gate_order",
            "diagnostics_profile",
            "fatal_categories",
            "fatal_codes",
            "top_n_per_category",
        ],
        "config",
    )
    version = _ensure_int(payload.get("schema_version"), "schema_version")
    if version != CONFIG_SCHEMA_VERSION:
        raise ConfigValidationError(f"Unsupported config schema_version: {version}")

    return {
        "schema_version": version,
        "include_globs": _ensure_list(payload.get("include_globs"), "include_globs"),
        "exclude_globs": _ensure_list(payload.get("exclude_globs"), "exclude_globs"),
        "max_files_changed": _ensure_int(payload.get("max_files_changed"), "max_files_changed"),
        "max_lines_added": _ensure_int(payload.get("max_lines_added"), "max_lines_added"),
        "max_lines_deleted": _ensure_int(payload.get("max_lines_deleted"), "max_lines_deleted"),
        "path_allowed": _ensure_list(payload.get("path_allowed"), "path_allowed"),
        "path_forbidden": _ensure_list(payload.get("path_forbidden"), "path_forbidden"),
        "module_name": str(payload.get("module_name")),
        "module_path": str(payload.get("module_path")),
        "gate_order": _ensure_list(payload.get("gate_order"), "gate_order"),
        "diagnostics_profile": str(payload.get("diagnostics_profile")),
        "fatal_categories": _ensure_list(payload.get("fatal_categories"), "fatal_categories"),
        "fatal_codes": _ensure_list(payload.get("fatal_codes"), "fatal_codes"),
        "top_n_per_category": _ensure_int(payload.get("top_n_per_category"), "top_n_per_category"),
    }


def load_config(path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Load and validate v2 config JSON."""
    payload = read_json(path)
    return validate_config(payload)


def save_config(payload: dict[str, Any], path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Any]:
    """Validate and atomically write v2 config JSON."""
    normalized = validate_config(payload)
    atomic_write_json(path, normalized)
    return normalized


def _convert_v1_intent(payload: dict[str, Any]) -> dict[str, Any]:
    intents = payload.get("intents")
    if not isinstance(intents, dict) or not intents:
        raise ConfigValidationError("Legacy intent config must define at least one intent")
    intent_id = sorted(intents.keys())[0]
    intent = intents[intent_id] or {}
    scope = intent.get("scope") or {}
    diagnostics_fatal = intent.get("diagnostics_fatal") or {}
    legacy_gate_order = [str(name) for name in (intent.get("gates") or [])]
    gate_alias = {
        "budgets": "budgets",
        "format": "ruff",
        "lint": "ruff",
        "tests": "pytest",
        "coverage": "coverage",
        "pyright": "pyright",
    }
    mapped_gates: list[str] = []
    for name in legacy_gate_order:
        mapped = gate_alias.get(name)
        if mapped and mapped not in mapped_gates:
            mapped_gates.append(mapped)
    if not mapped_gates:
        mapped_gates = list(DEFAULT_GATE_ORDER)

    return {
        "schema_version": LEGACY_INTENT_SCHEMA_VERSION,
        "intent_id": str(intent_id),
        "description": str(intent.get("description", "")),
        "policy": {
            "include_globs": [str(item) for item in (scope.get("include") or ["**"])],
            "exclude_globs": [str(item) for item in (scope.get("exclude") or [".governor/**"])],
            "budgets": {
                "max_files_changed": int(
                    (intent.get("diff_budgets") or {}).get("max_files_changed", 0)
                ),
                "max_lines_added": int(
                    (intent.get("diff_budgets") or {}).get("max_lines_added", 0)
                ),
                "max_lines_deleted": int(
                    (intent.get("diff_budgets") or {}).get("max_lines_removed", 0)
                ),
            },
            "path_rules": {
                "allowed": [str(item) for item in (intent.get("allowed_paths") or [])],
                "forbidden": [str(item) for item in (intent.get("forbidden_paths") or [])],
            },
            "diagnostics": {
                "profile": str(intent.get("diagnostics_profile") or "default"),
                "fatal_categories": [
                    str(item) for item in (diagnostics_fatal.get("categories") or [])
                ],
                "fatal_codes": [str(item) for item in (diagnostics_fatal.get("codes") or [])],
            },
        },
        "module": {
            "name": "python",
            "path": str(DEFAULT_MODULE_PATH),
            "gate_order": mapped_gates,
        },
        "diagnostics_profiles": copy.deepcopy(payload.get("diagnostics_profiles") or {}),
    }


def _read_legacy_intent(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as handle:
        raw = yaml.safe_load(handle) or {}
    if not isinstance(raw, dict):
        return None
    if "version" in raw and "schema_version" not in raw:
        raw = _convert_v1_intent(raw)
    if int(raw.get("schema_version", 0)) != LEGACY_INTENT_SCHEMA_VERSION:
        return None
    if not isinstance(raw.get("policy"), dict) or not isinstance(raw.get("module"), dict):
        return None
    return raw


def _migrate_v2_config(
    legacy_config: dict[str, Any],
    legacy_intent: dict[str, Any] | None,
) -> dict[str, Any]:
    include_globs = [str(item) for item in legacy_config.get("include_globs") or []]
    exclude_globs = [str(item) for item in legacy_config.get("exclude_globs") or []]
    max_files_changed = int(legacy_config.get("max_files_changed") or 0)
    max_lines_added = int(legacy_config.get("max_lines_added") or 0)
    max_lines_deleted = int(legacy_config.get("max_lines_deleted") or 0)
    module_name = str(legacy_config.get("module_name") or "python")
    module_path = str(legacy_config.get("module_path") or DEFAULT_MODULE_PATH)
    gate_order = list(DEFAULT_GATE_ORDER)
    diagnostics_profile = str(legacy_config.get("diagnostics_profile") or "default")
    fatal_categories: list[str] = []
    fatal_codes: list[str] = []
    path_allowed: list[str] = []
    path_forbidden: list[str] = []

    if legacy_intent:
        policy = legacy_intent.get("policy") or {}
        budgets = policy.get("budgets") or {}
        diagnostics = policy.get("diagnostics") or {}
        path_rules = policy.get("path_rules") or {}
        module = legacy_intent.get("module") or {}

        include_globs = [str(item) for item in (policy.get("include_globs") or include_globs)]
        exclude_globs = [str(item) for item in (policy.get("exclude_globs") or exclude_globs)]

        max_files_changed = int(budgets.get("max_files_changed") or max_files_changed)
        max_lines_added = int(budgets.get("max_lines_added") or max_lines_added)
        max_lines_deleted = int(budgets.get("max_lines_deleted") or max_lines_deleted)

        path_allowed = [str(item) for item in (path_rules.get("allowed") or [])]
        path_forbidden = [str(item) for item in (path_rules.get("forbidden") or [])]

        module_name = str(module.get("name") or module_name)
        module_path = str(module.get("path") or module_path)
        gate_order = [str(item) for item in (module.get("gate_order") or gate_order)]

        diagnostics_profile = str(diagnostics.get("profile") or diagnostics_profile)
        fatal_categories = [str(item) for item in (diagnostics.get("fatal_categories") or [])]
        fatal_codes = [str(item) for item in (diagnostics.get("fatal_codes") or [])]

    migrated = {
        "schema_version": CONFIG_SCHEMA_VERSION,
        "include_globs": include_globs,
        "exclude_globs": exclude_globs,
        "max_files_changed": max_files_changed,
        "max_lines_added": max_lines_added,
        "max_lines_deleted": max_lines_deleted,
        "path_allowed": path_allowed,
        "path_forbidden": path_forbidden,
        "module_name": module_name,
        "module_path": module_path,
        "gate_order": gate_order,
        "diagnostics_profile": diagnostics_profile,
        "fatal_categories": fatal_categories,
        "fatal_codes": fatal_codes,
        "top_n_per_category": int(legacy_config.get("top_n_per_category") or 10),
    }
    return validate_config(migrated)


def ensure_default_files(repo_root: Path) -> None:
    """Ensure `.governor/config.json` exists and is migrated to schema v3."""
    config_path = repo_root / DEFAULT_CONFIG_PATH
    legacy_intent = _read_legacy_intent(repo_root / DEFAULT_INTENT_PATH)

    if config_path.exists():
        payload = read_json(config_path)
        if not isinstance(payload, dict):
            raise ConfigValidationError("Config file must contain a JSON object")

        version = int(payload.get("schema_version", 0))
        if version == CONFIG_SCHEMA_VERSION:
            normalized = validate_config(payload)
        elif version == LEGACY_CONFIG_SCHEMA_VERSION:
            normalized = _migrate_v2_config(payload, legacy_intent)
        else:
            raise ConfigValidationError(f"Unsupported config schema_version: {version}")
    else:
        if legacy_intent:
            normalized = _migrate_v2_config(_legacy_default_config_v2(), legacy_intent)
        else:
            normalized = validate_config(default_config())

    if normalized.get("gate_order") == LEGACY_GATE_ORDER:
        normalized = {**normalized, "gate_order": list(DEFAULT_GATE_ORDER)}

    atomic_write_json(config_path, normalized)


def merged_policy(config: dict[str, Any]) -> dict[str, Any]:
    """Return normalized effective policy from config-only architecture."""
    return {
        "include_globs": [str(item) for item in config["include_globs"]],
        "exclude_globs": [str(item) for item in config["exclude_globs"]],
        "max_files_changed": int(config["max_files_changed"]),
        "max_lines_added": int(config["max_lines_added"]),
        "max_lines_deleted": int(config["max_lines_deleted"]),
        "module_name": str(config["module_name"]),
        "module_path": str(config["module_path"]),
        "gate_order": [str(item) for item in config["gate_order"]],
        "diagnostics_profile": str(config["diagnostics_profile"]),
        "fatal_categories": [str(item) for item in config["fatal_categories"]],
        "fatal_codes": [str(item) for item in config["fatal_codes"]],
        "path_allowed": [str(item) for item in config["path_allowed"]],
        "path_forbidden": [str(item) for item in config["path_forbidden"]],
        "top_n_per_category": int(config["top_n_per_category"]),
    }
