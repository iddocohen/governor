from __future__ import annotations

import dataclasses
from typing import Any

import yaml


class ConfigError(RuntimeError):
    """Raised when governor.intent.yaml is invalid."""


@dataclasses.dataclass(frozen=True)
class GateSpec:
    """Gate definition from governor.intent.yaml."""

    kind: str
    cmd: str


@dataclasses.dataclass(frozen=True)
class PathsConfig:
    """Paths for generated artifacts."""

    evidence_dir: str
    outputs_path: str
    sarif_path: str


@dataclasses.dataclass(frozen=True)
class DiagnosticsProfile:
    """Diagnostics profile configuration."""

    name: str
    data: dict[str, Any]


@dataclasses.dataclass(frozen=True)
class IntentConfig:
    """Intent configuration loaded from YAML."""

    intent_id: str
    description: str
    scope_include: list[str]
    scope_exclude: list[str]
    gates: list[str]
    diagnostics_profile: str
    diagnostics_fatal: dict[str, list[str]]
    diff_budgets: dict[str, Any]
    allowed_paths: list[str]
    forbidden_paths: list[str]


@dataclasses.dataclass(frozen=True)
class Config:
    """Root configuration loaded from governor.intent.yaml."""

    version: int
    env: dict[str, str]
    template_safety: dict[str, Any]
    paths: PathsConfig
    gates: dict[str, GateSpec]
    diagnostics_profiles: dict[str, DiagnosticsProfile]
    intents: dict[str, IntentConfig]


def _ensure_mapping(value: Any, label: str) -> dict[str, Any]:
    """Ensure value is a mapping."""
    if not isinstance(value, dict):
        raise ConfigError(f"{label} must be a mapping")
    return value


def _ensure_list(value: Any, label: str) -> list[Any]:
    """Ensure value is a list."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise ConfigError(f"{label} must be a list")
    return value


def _ensure_only_keys(mapping: dict[str, Any], allowed: set[str], label: str) -> None:
    """Ensure mapping contains only allowed keys."""
    extra = [key for key in mapping if key not in allowed]
    if extra:
        raise ConfigError(f"{label} contains unsupported keys: {', '.join(extra)}")


def _require_keys(mapping: dict[str, Any], required: set[str], label: str) -> None:
    """Ensure mapping contains required keys."""
    missing = [key for key in required if key not in mapping]
    if missing:
        raise ConfigError(f"{label} missing required keys: {', '.join(missing)}")


def _parse_gate(name: str, data: Any) -> GateSpec:
    """Parse a gate spec from configuration."""
    gate_data = _ensure_mapping(data, f"gate {name}")
    _require_keys(gate_data, {"kind", "cmd"}, f"gate {name}")
    _ensure_only_keys(gate_data, {"kind", "cmd"}, f"gate {name}")
    kind = str(gate_data["kind"])
    if kind not in {"shell", "python"}:
        raise ConfigError(f"gate {name} has invalid kind: {kind}")
    cmd = str(gate_data["cmd"]).strip()
    if not cmd:
        raise ConfigError(f"gate {name} has empty cmd")
    return GateSpec(kind=kind, cmd=cmd)


def _parse_env(data: Any) -> dict[str, str]:
    """Parse environment mapping."""
    env = _ensure_mapping(data, "env")
    return {str(key): str(value) for key, value in env.items()}


def _parse_paths(data: Any) -> PathsConfig:
    """Parse paths mapping."""
    paths = _ensure_mapping(data, "paths")
    _require_keys(paths, {"evidence_dir", "outputs_path", "sarif_path"}, "paths")
    _ensure_only_keys(paths, {"evidence_dir", "outputs_path", "sarif_path"}, "paths")
    return PathsConfig(
        evidence_dir=str(paths["evidence_dir"]),
        outputs_path=str(paths["outputs_path"]),
        sarif_path=str(paths["sarif_path"]),
    )


def _parse_diagnostics_profiles(data: Any) -> dict[str, DiagnosticsProfile]:
    """Parse diagnostics profiles mapping."""
    profiles = _ensure_mapping(data, "diagnostics_profiles")
    parsed: dict[str, DiagnosticsProfile] = {}
    for name, profile_data in profiles.items():
        profile_map = _ensure_mapping(profile_data, f"diagnostics_profiles.{name}")
        parsed[str(name)] = DiagnosticsProfile(name=str(name), data=profile_map)
    if not parsed:
        raise ConfigError("diagnostics_profiles must define at least one profile")
    return parsed


def _parse_scope(intent_map: dict[str, Any], name: str) -> tuple[list[Any], list[Any]]:
    scope = _ensure_mapping(intent_map["scope"], f"intents.{name}.scope")
    _require_keys(scope, {"include", "exclude"}, f"intents.{name}.scope")
    include = _ensure_list(scope.get("include"), f"intents.{name}.scope.include")
    exclude = _ensure_list(scope.get("exclude"), f"intents.{name}.scope.exclude")
    return include, exclude


def _parse_diagnostics_fatal(intent_map: dict[str, Any], name: str) -> dict[str, list[str]]:
    diagnostics_fatal = _ensure_mapping(
        intent_map.get("diagnostics_fatal"), f"intents.{name}.diagnostics_fatal"
    )
    _require_keys(
        diagnostics_fatal,
        {"categories", "codes"},
        f"intents.{name}.diagnostics_fatal",
    )
    return {
        "categories": [str(c) for c in diagnostics_fatal.get("categories") or []],
        "codes": [str(c) for c in diagnostics_fatal.get("codes") or []],
    }


def _parse_intent(name: str, intent_data: Any) -> IntentConfig:
    intent_map = _ensure_mapping(intent_data, f"intents.{name}")
    _require_keys(
        intent_map,
        {
            "description",
            "scope",
            "gates",
            "diagnostics_profile",
            "diagnostics_fatal",
            "diff_budgets",
            "allowed_paths",
            "forbidden_paths",
        },
        f"intents.{name}",
    )
    include, exclude = _parse_scope(intent_map, name)
    gates = _ensure_list(intent_map.get("gates"), f"intents.{name}.gates")
    diagnostics_fatal = _parse_diagnostics_fatal(intent_map, name)
    return IntentConfig(
        intent_id=str(name),
        description=str(intent_map.get("description", "")),
        scope_include=[str(p) for p in include],
        scope_exclude=[str(p) for p in exclude],
        gates=[str(g) for g in gates],
        diagnostics_profile=str(intent_map.get("diagnostics_profile")),
        diagnostics_fatal=diagnostics_fatal,
        diff_budgets=dict(intent_map.get("diff_budgets") or {}),
        allowed_paths=[str(p) for p in intent_map.get("allowed_paths") or []],
        forbidden_paths=[str(p) for p in intent_map.get("forbidden_paths") or []],
    )


def _parse_intents(data: Any) -> dict[str, IntentConfig]:
    """Parse intents mapping."""
    intents = _ensure_mapping(data, "intents")
    parsed: dict[str, IntentConfig] = {}
    for name, intent_data in intents.items():
        parsed[str(name)] = _parse_intent(str(name), intent_data)
    if not parsed:
        raise ConfigError("intents must define at least one intent")
    return parsed


def _validate_root(data: dict[str, Any], path: str) -> None:
    _ensure_only_keys(
        data,
        {
            "version",
            "env",
            "template_safety",
            "paths",
            "gates",
            "diagnostics_profiles",
            "intents",
        },
        path,
    )
    _require_keys(
        data,
        {
            "version",
            "env",
            "template_safety",
            "paths",
            "gates",
            "diagnostics_profiles",
            "intents",
        },
        path,
    )


def _parse_gates(data: Any) -> dict[str, GateSpec]:
    gates_map = _ensure_mapping(data, "gates")
    gates: dict[str, GateSpec] = {}
    for name, gate_data in gates_map.items():
        gates[str(name)] = _parse_gate(str(name), gate_data)
    return gates


def load_config(path: str = "governor.intent.yaml") -> Config:
    """Load governor.intent.yaml into a Config object."""
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if data is None:
        data = {}
    data = _ensure_mapping(data, path)
    _validate_root(data, path)

    version = int(data["version"])
    if version != 1:
        raise ConfigError(f"Unsupported governor.intent.yaml version: {version}")

    env = _parse_env(data.get("env", {}))
    template_safety = _ensure_mapping(data.get("template_safety"), "template_safety")
    paths = _parse_paths(data["paths"])

    gates = _parse_gates(data["gates"])

    diagnostics_profiles = _parse_diagnostics_profiles(data["diagnostics_profiles"])
    intents = _parse_intents(data["intents"])

    return Config(
        version=version,
        env=env,
        template_safety=template_safety,
        paths=paths,
        gates=gates,
        diagnostics_profiles=diagnostics_profiles,
        intents=intents,
    )
