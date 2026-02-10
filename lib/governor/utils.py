from __future__ import annotations

from .diff import DiffResult


def changed_python_files(diff: DiffResult) -> list[str]:
    """Return changed Python file paths."""
    return [path for path in diff.changed_files if path.endswith(".py")]


def tail_text(text: str | None, limit: int = 1000) -> str:
    """Return the last `limit` characters of text."""
    if not text:
        return ""
    if len(text) <= limit:
        return text
    return text[-limit:]
