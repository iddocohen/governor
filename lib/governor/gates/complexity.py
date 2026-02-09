from __future__ import annotations

from typing import Any


def run(*, repo_root: str, diff, policies: dict[str, Any]) -> tuple[bool, str]:
    """Check simplicity limits for changed Python files."""
    from governor.policy import simplicity_issues

    issues = simplicity_issues(diff, repo_root, policies.get("simplicity", {}))
    if not issues:
        return True, ""
    return False, "\n".join(issues)
