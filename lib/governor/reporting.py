"""Helpers for rendering diagnostics output and environment metadata."""

from __future__ import annotations

import json
import os
import platform
import subprocess
import sys
from typing import Any

from governor.diagnostics.model import Diagnostic


def _tool_version(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return "missing"
    output = proc.stdout.strip() or proc.stderr.strip()
    return output.split("\n", 1)[0]


def environment_summary() -> dict[str, Any]:
    """Return deterministic environment metadata."""
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "tools": {
            "ruff": _tool_version(["ruff", "--version"]),
            "black": _tool_version(["black", "--version"]),
            "pytest": _tool_version(["pytest", "--version"]),
        },
    }


def annotation_line(diag: Diagnostic) -> str:
    """Render a GitHub annotation line for a diagnostic."""
    level = "notice"
    if diag.severity == "warn":
        level = "warning"
    if diag.severity == "error":
        level = "error"
    location = ""
    if diag.location:
        line = diag.location.line or 1
        column = diag.location.column or 1
        location = f"file={diag.location.path},line={line},col={column}"
    message = f"[{diag.code}] {diag.message}"
    if diag.fix:
        message = f"{message} ({diag.fix})"
    return f"::{level} {location}::{message}".strip()


def emit_annotations(diagnostics: list[Diagnostic]) -> None:
    """Emit GitHub annotations for diagnostics."""
    for diag in diagnostics:
        sys.stdout.write(annotation_line(diag) + "\n")


def _sarif_rules(diagnostics: list[Diagnostic]) -> dict[str, dict[str, Any]]:
    rules: dict[str, dict[str, Any]] = {}
    for diag in diagnostics:
        rules.setdefault(
            diag.code,
            {
                "id": diag.code,
                "name": diag.code,
                "shortDescription": {"text": diag.message},
                "fullDescription": {"text": diag.fix or diag.message},
            },
        )
    return rules


def _sarif_result(diag: Diagnostic) -> dict[str, Any]:
    result = {
        "ruleId": diag.code,
        "level": "warning" if diag.severity == "warn" else diag.severity,
        "message": {"text": diag.message},
    }
    if diag.location:
        result["locations"] = [
            {
                "physicalLocation": {
                    "artifactLocation": {"uri": diag.location.path},
                    "region": {
                        "startLine": diag.location.line or 1,
                        "startColumn": diag.location.column or 1,
                    },
                }
            }
        ]
    return result


def write_sarif(diagnostics: list[Diagnostic], path: str) -> None:
    """Write SARIF output to disk."""
    if not path:
        return
    rules = _sarif_rules(diagnostics)
    results = [_sarif_result(diag) for diag in diagnostics]
    sarif = {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Governor",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sarif, f, indent=2)
