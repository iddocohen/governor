import subprocess
from pathlib import Path


def run_git(cmd: str, cwd: Path) -> str:
    """Run a git command and return stdout."""
    result = subprocess.run(cmd, cwd=cwd, shell=True, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(result.stderr)
    return result.stdout.strip()
