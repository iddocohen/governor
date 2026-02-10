"""Shared helpers for gate execution."""

from __future__ import annotations

import os


def with_repo_venv(env: dict[str, str], repo_root: str) -> dict[str, str]:
    """Prefer the repo-local virtualenv when present."""
    venv_root = os.path.join(repo_root, ".venv")
    bin_path = os.path.join(venv_root, "bin")
    if not os.path.isdir(bin_path):
        return env
    updated = dict(env)
    updated["PATH"] = f"{bin_path}{os.pathsep}{env.get('PATH', '')}"
    updated.setdefault("VIRTUAL_ENV", venv_root)
    return updated
