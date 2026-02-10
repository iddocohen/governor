from __future__ import annotations

import dataclasses
from typing import Any

import yaml


class ConfigError(RuntimeError):
    """Raised when governor.yaml is invalid."""


@dataclasses.dataclass(frozen=True)
class GateSpec:
    """Gate definition from governor.yaml."""

    kind: str
    cmd: str


@dataclasses.dataclass(frozen=True)
class Profile:
    """Profile configuration with policies, gates, and environment."""

    name: str
    env: dict[str, str]
    policies: dict[str, Any]
    gates: dict[str, GateSpec]


@dataclasses.dataclass(frozen=True)
class Config:
    """Root configuration loaded from governor.yaml."""

    schema_version: int
    profiles: dict[str, Profile]


def _ensure_mapping(value: Any, label: str) -> dict[str, Any]:
    """Ensure value is a mapping."""
    if not isinstance(value, dict):
        raise ConfigError(f"{label} must be a mapping")
    return value


def _ensure_only_keys(mapping: dict[str, Any], allowed: set[str], label: str) -> None:
    """Ensure mapping contains only allowed keys."""
    extra = [key for key in mapping.keys() if key not in allowed]
    if extra:
        raise ConfigError(f"{label} contains unsupported keys: {', '.join(extra)}")


def _require_keys(mapping: dict[str, Any], required: set[str], label: str) -> None:
    """Ensure mapping contains required keys."""
    missing = [key for key in required if key not in mapping]
    if missing:
        raise ConfigError(f"{label} missing required keys: {', '.join(missing)}")


def _parse_gate(name: str, data: Any) -> GateSpec:
    """Parse a gate spec from governor.yaml."""
    gate_data = _ensure_mapping(data, f"gate {name}")
    _require_keys(gate_data, {"kind", "cmd"}, f"gate {name}")
    _ensure_only_keys(gate_data, {"kind", "cmd"}, f"gate {name}")
    kind = str(gate_data["kind"])
    if kind not in {"shell", "python"}:
        raise ConfigError(f"gate {name} has invalid kind: {kind}")
    cmd = str(gate_data["cmd"])
    if not cmd:
        raise ConfigError(f"gate {name} has empty cmd")
    return GateSpec(kind=kind, cmd=cmd)


def _parse_env(data: Any, profile_name: str) -> dict[str, str]:
    """Parse env mapping for a profile."""
    env = _ensure_mapping(data, f"profiles.{profile_name}.env")
    return {str(key): str(value) for key, value in env.items()}


def _parse_policies(data: Any, profile_name: str) -> dict[str, Any]:
    """Parse policies for a profile."""
    policies = _ensure_mapping(data, f"profiles.{profile_name}.policies")
    required = {
        "diff_budgets",
        "simplicity",
        "evidence_retention",
        "public_api",
        "slop_diff",
        "docs_policy",
        "analysis",
        "template_safety",
    }
    _require_keys(policies, required, f"profiles.{profile_name}.policies")
    _ensure_only_keys(policies, required, f"profiles.{profile_name}.policies")
    return policies


def _parse_gates(data: Any, profile_name: str) -> dict[str, GateSpec]:
    """Parse gate definitions for a profile."""
    gates_data = _ensure_mapping(data, f"profiles.{profile_name}.gates")
    gates: dict[str, GateSpec] = {}
    for name, gate_data in gates_data.items():
        gates[str(name)] = _parse_gate(str(name), gate_data)
    return gates


def load_config(path: str = "governor.yaml") -> Config:
    """Load governor.yaml (schema v2) into a Config object."""
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    data = _ensure_mapping(data, "governor.yaml")
    _ensure_only_keys(data, {"schema_version", "profiles"}, "governor.yaml")
    _require_keys(data, {"schema_version", "profiles"}, "governor.yaml")

    schema_version = int(data["schema_version"])
    if schema_version != 2:
        raise ConfigError(f"Unsupported governor.yaml schema_version: {schema_version}")

    profiles_raw = _ensure_mapping(data["profiles"], "governor.yaml.profiles")
    profiles: dict[str, Profile] = {}
    for name, profile_data in profiles_raw.items():
        profile_map = _ensure_mapping(profile_data, f"profiles.{name}")
        _require_keys(profile_map, {"env", "policies", "gates"}, f"profiles.{name}")
        _ensure_only_keys(profile_map, {"env", "policies", "gates"}, f"profiles.{name}")
        env = _parse_env(profile_map["env"], str(name))
        policies = _parse_policies(profile_map["policies"], str(name))
        gates = _parse_gates(profile_map["gates"], str(name))
        profiles[str(name)] = Profile(name=str(name), env=env, policies=policies, gates=gates)

    if not profiles:
        raise ConfigError("governor.yaml must define at least one profile")
    return Config(schema_version=schema_version, profiles=profiles)
