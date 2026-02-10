"""Pyright gate implementation."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from typing import Any

from governor.config import Config
from governor.gate_utils import with_repo_venv
from governor.intent import IntentConfig


def pyright_config(settings: dict[str, Any]) -> dict[str, Any]:
    """Build the pyright config payload for a gate run."""
    mode = str(settings.get("mode", "basic"))
    include = [str(p) for p in (settings.get("include") or ["lib"])]
    exclude = [str(p) for p in (settings.get("exclude") or [])]
    config: dict[str, Any] = {
        "typeCheckingMode": mode,
        "include": include,
    }
    if exclude:
        config["exclude"] = exclude
    python_version = settings.get("python_version")
    if python_version:
        config["pythonVersion"] = str(python_version)
    venv_path = settings.get("venv_path")
    venv_name = settings.get("venv")
    if venv_path:
        config["venvPath"] = str(venv_path)
    if venv_name:
        config["venv"] = str(venv_name)
    return config


def pyright_command() -> list[str]:
    """Resolve the pyright command to execute."""
    pyright = shutil.which("pyright")
    if pyright:
        return [pyright]
    return [sys.executable, "-m", "pyright"]


def run_pyright(
    *,
    repo_root: str,
    intent: IntentConfig,
    config: Config,
    **_kwargs: Any,
) -> tuple[bool, str]:
    """Run pyright with the profile-specific configuration."""
    profile = config.diagnostics_profiles[intent.diagnostics_profile].data
    settings = profile.get("pyright", {})
    mode = str(settings.get("mode", "basic"))
    if mode == "off":
        return True, "Pyright skipped (mode=off)."

    config_payload = pyright_config(settings)
    config_path = os.path.join(repo_root, ".governor", "pyrightconfig.json")
    os.makedirs(os.path.dirname(config_path), exist_ok=True)
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump(config_payload, f, indent=2, sort_keys=True)
    cmd = pyright_command()
    cmd.extend(["--project", config_path])
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        env=with_repo_venv(dict(os.environ), repo_root),
        check=False,
    )
    output = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode == 0, output.strip()
