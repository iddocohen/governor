from __future__ import annotations

from typing import Any


def run(*, repo_root: str, diff, policies: dict[str, Any]) -> tuple[bool, str]:
    """Check docstring policy for changed Python files."""
    from governor.policy import docstring_issues

    issues = docstring_issues(diff, repo_root, policies.get("docs_policy", {}))
    if not issues:
        return True, ""
    return False, "\n".join(issues)
