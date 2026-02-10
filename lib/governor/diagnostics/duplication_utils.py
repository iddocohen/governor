"""Shared helpers for duplication diagnostics."""

from __future__ import annotations

import hashlib


def normalize_text(content: str) -> str:
    lines = [line.rstrip() for line in content.splitlines()]
    return "\n".join(lines).strip()


def normalize_line(line: str) -> str:
    return " ".join(line.strip().split())


def hash_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()
