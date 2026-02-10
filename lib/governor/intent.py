"""Intent resolution for Governor runs."""

from __future__ import annotations

from .config import Config, ConfigError, DiagnosticsProfile, IntentConfig


class IntentError(RuntimeError):
    """Raised when an intent cannot be resolved."""


def resolve_intent(config: Config, intent_id: str) -> IntentConfig:
    """Resolve an intent id against configuration."""
    if intent_id not in config.intents:
        raise IntentError(f"Intent not found: {intent_id}")
    intent = config.intents[intent_id]
    if intent.diagnostics_profile not in config.diagnostics_profiles:
        raise IntentError(
            f"Diagnostics profile '{intent.diagnostics_profile}' not defined for intent {intent_id}"
        )
    for gate_name in intent.gates:
        if gate_name not in config.gates:
            raise IntentError(f"Gate '{gate_name}' not defined in configuration")
    return intent


def resolve_profile(config: Config, profile_name: str) -> DiagnosticsProfile:
    """Return the diagnostics profile for a given name."""
    if profile_name not in config.diagnostics_profiles:
        raise ConfigError(f"Diagnostics profile not found: {profile_name}")
    return config.diagnostics_profiles[profile_name]
