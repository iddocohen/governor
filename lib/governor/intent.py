from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any

import yaml


class IntentError(RuntimeError):
    """Raised when an intent file is invalid."""


@dataclasses.dataclass(frozen=True)
class Intent:
    """Intent definition loaded from intents/*.yaml."""

    version: int
    intent_id: str
    profile: str
    scope_include: list[str]
    scope_exclude: list[str]
    require: list[str]
    overrides: dict[str, Any]


def _ensure_mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise IntentError(f"{label} must be a mapping")
    return value


def _require_keys(mapping: dict[str, Any], required: set[str], label: str) -> None:
    missing = [key for key in required if key not in mapping]
    if missing:
        raise IntentError(f"{label} missing required keys: {', '.join(missing)}")


def _ensure_only_keys(mapping: dict[str, Any], allowed: set[str], label: str) -> None:
    extra = [key for key in mapping.keys() if key not in allowed]
    if extra:
        raise IntentError(f"{label} contains unsupported keys: {', '.join(extra)}")


def load_intent(intent_id: str, repo_root: str = ".") -> Intent:
    """Load an intent by id from intents/<id>.yaml."""
    path = Path(repo_root, "intents", f"{intent_id}.yaml")
    if not path.exists():
        raise IntentError(f"Intent not found: {path}")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    data = _ensure_mapping(data, f"intent {path}")
    _ensure_only_keys(
        data, {"version", "id", "profile", "scope", "require", "overrides"}, str(path)
    )
    _require_keys(data, {"version", "id", "profile", "scope", "require", "overrides"}, str(path))

    version = int(data["version"])
    if version != 1:
        raise IntentError(f"Unsupported intent version: {version}")
    intent_name = str(data["id"])
    if intent_name != intent_id:
        raise IntentError(f"Intent id mismatch: expected {intent_id}, got {intent_name}")

    scope = _ensure_mapping(data["scope"], f"intent {intent_id} scope")
    _ensure_only_keys(scope, {"include", "exclude"}, f"intent {intent_id} scope")
    _require_keys(scope, {"include", "exclude"}, f"intent {intent_id} scope")
    include = list(scope.get("include") or [])
    exclude = list(scope.get("exclude") or [])

    require = list(data.get("require") or [])
    overrides = _ensure_mapping(data.get("overrides") or {}, f"intent {intent_id} overrides")
    return Intent(
        version=version,
        intent_id=intent_id,
        profile=str(data["profile"]),
        scope_include=[str(p) for p in include],
        scope_exclude=[str(p) for p in exclude],
        require=[str(g) for g in require],
        overrides=overrides,
    )
