"""Snapshot utilities for diagnostics collection."""

from __future__ import annotations

import os

from governor.diff import read_file_at_commit


def read_head_file(repo_root: str, path: str) -> str | None:
    """Read a file from the working tree."""
    try:
        with open(os.path.join(repo_root, path), "rb") as handle:
            data = handle.read()
    except FileNotFoundError:
        return None
    if b"\x00" in data:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def build_snapshot(repo_root: str, sha: str | None, paths: list[str]) -> dict[str, str]:
    """Build a snapshot mapping of file contents."""
    snapshot: dict[str, str] = {}
    for path in paths:
        content = (
            read_file_at_commit(repo_root, sha, path) if sha else read_head_file(repo_root, path)
        )
        if content is None:
            continue
        snapshot[path] = content
    return snapshot
