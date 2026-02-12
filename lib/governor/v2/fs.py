"""Filesystem helpers for deterministic v2 writes."""

from __future__ import annotations

import gzip
import json
import os
import tempfile
from pathlib import Path
from typing import Any


class V2Error(RuntimeError):
    """Raised for Governor v2 errors."""


def ensure_dir(path: Path) -> None:
    """Create a directory if needed."""
    path.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, payload: dict[str, Any]) -> None:
    """Write JSON with deterministic formatting."""
    ensure_dir(path.parent)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def read_json(path: Path) -> dict[str, Any]:
    """Read JSON object from disk."""
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise V2Error(f"Expected JSON object in {path}")
    return data


def atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write JSON object in the destination directory."""
    ensure_dir(path.parent)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
        prefix=f".{path.name}.",
        suffix=".tmp",
    ) as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")
        temp_name = handle.name
    os.replace(temp_name, path)


def atomic_write_text(path: Path, content: str) -> None:
    """Atomically write text file in the destination directory."""
    ensure_dir(path.parent)
    with tempfile.NamedTemporaryFile(
        "w",
        encoding="utf-8",
        dir=path.parent,
        delete=False,
        prefix=f".{path.name}.",
        suffix=".tmp",
    ) as handle:
        handle.write(content)
        temp_name = handle.name
    os.replace(temp_name, path)


def append_jsonl(path: Path, payload: dict[str, Any]) -> None:
    """Append one JSON object line with deterministic key ordering."""
    ensure_dir(path.parent)
    line = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line)
        handle.write("\n")


def write_gzip_text(path: Path, content: str) -> None:
    """Write text payload compressed with gzip."""
    ensure_dir(path.parent)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write(content)


def write_gzip_json(path: Path, payload: Any) -> None:
    """Write JSON payload compressed with gzip."""
    ensure_dir(path.parent)
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        json.dump(payload, handle, sort_keys=True)
        handle.write("\n")
