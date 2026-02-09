from __future__ import annotations

from typing import Any


def run(*, repo_root: str, diff, policies: dict[str, Any]) -> tuple[bool, str]:
    """Check doc/type/test requirements for new public symbols."""
    from governor.slop_checks import public_symbol_issues

    settings = dict(policies.get("public_api", {}))
    issues = public_symbol_issues(diff, repo_root, settings)
    if not issues:
        return True, ""
    return False, "\n".join(issues)
