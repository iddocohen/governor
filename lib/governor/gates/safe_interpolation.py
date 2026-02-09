from __future__ import annotations

from typing import Any


def run(*, repo_root: str, diff, policies: dict[str, Any]) -> tuple[bool, str]:
    """Validate template safety policy."""
    from governor.render import validate_template_policy

    policy = policies.get("template_safety", {})
    ok, message = validate_template_policy(policy)
    return ok, message
