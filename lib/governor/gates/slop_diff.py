from __future__ import annotations

from typing import Any


def run(*, repo_root: str, diff, policies: dict[str, Any]) -> tuple[bool, str]:
    """Check diff-scoped slop heuristics."""
    from governor.slop_checks import slop_diff_issues

    issues = slop_diff_issues(diff, repo_root, policies.get("slop_diff", {}))
    if not issues:
        return True, ""
    return False, "\n".join(issues)
