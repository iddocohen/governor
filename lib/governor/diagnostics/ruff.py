"""Ruff diagnostics collection for Governor."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation


def _category_for_code(code: str) -> str:
    """Map Ruff codes to diagnostic categories."""
    if code.startswith("SIM"):
        return "simplicity"
    if code.startswith("C4"):
        return "maintainability"
    if code.startswith("B"):
        return "risk"
    if code.startswith("UP"):
        return "maintainability"
    if code.startswith("PERF"):
        return "perf"
    if code.startswith("D"):
        return "docs"
    return "maintainability"


def _ruff_command(select: list[str], ignore: list[str]) -> list[str]:
    """Build Ruff command for JSON output."""
    ruff = shutil.which("ruff")
    if ruff:
        cmd = [os.path.abspath(ruff), "check", "--output-format", "json"]
    else:
        cmd = [sys.executable, "-m", "ruff", "check", "--output-format", "json"]
    if select:
        cmd.extend(["--select", ",".join(select)])
    if ignore:
        cmd.extend(["--ignore", ",".join(ignore)])
    return cmd


def _run_ruff_for_content(
    repo_root: str, path: str, content: str, select: list[str], ignore: list[str]
) -> list[dict[str, Any]]:
    cmd = _ruff_command(select, ignore)
    cmd.extend(["--stdin-filename", path, "-"])
    proc = subprocess.run(
        cmd,
        input=content,
        text=True,
        cwd=repo_root,
        capture_output=True,
        check=False,
        env={**os.environ},
    )
    output = proc.stdout.strip()
    if not output:
        return []
    try:
        return json.loads(output)
    except json.JSONDecodeError:
        return []


def collect_ruff_diagnostics(
    snapshot: dict[str, str], repo_root: str, ruff_config: dict[str, Any]
) -> list[Diagnostic]:
    """Collect Ruff diagnostics from snapshot content."""
    select = [str(code) for code in ruff_config.get("select") or []]
    ignore = [str(code) for code in ruff_config.get("ignore") or []]
    severity_default = str(ruff_config.get("severity", "warn"))
    code_severity = {str(k): str(v) for k, v in (ruff_config.get("code_severity") or {}).items()}

    diagnostics: list[Diagnostic] = []
    for path in sorted(snapshot):
        content = snapshot[path]
        if not path.endswith(".py"):
            continue
        items = _run_ruff_for_content(repo_root, path, content, select, ignore)
        for item in items:
            code = str(item.get("code"))
            location = item.get("location") or {}
            line = location.get("row")
            column = location.get("column")
            message = str(item.get("message") or "")
            fix = ""
            if item.get("fix"):
                fix = str(item["fix"].get("message") or "")
            severity = code_severity.get(code, severity_default)
            diagnostics.append(
                Diagnostic(
                    code=f"GOV_RUFF_{code}",
                    severity=severity,
                    category=_category_for_code(code),
                    message=message,
                    fix=fix,
                    location=DiagnosticLocation(path=path, line=line, column=column),
                    evidence=[f"ruff:{code}"],
                )
            )
    return diagnostics
