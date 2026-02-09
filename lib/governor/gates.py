from __future__ import annotations

import dataclasses
import subprocess


@dataclasses.dataclass
class GateResult:
    """Result of a single gate command execution."""

    name: str
    command: str
    exit_code: int
    stdout: str
    stderr: str
    optional: bool = False

    @property
    def passed(self) -> bool:
        """True when the gate command exited successfully."""
        return self.exit_code == 0


class GateConfigError(RuntimeError):
    """Raised when a requested gate is missing configuration."""

    pass


def run_gates(
    required: list[str],
    config_gates: dict[str, str],
    repo_root: str = ".",
    optional: list[str] | None = None,
) -> tuple[list[GateResult], bool]:
    """Run required gates; optional gates only warn."""
    results: list[GateResult] = []
    overall_passed = True
    for gate in required:
        result = _run_gate(gate, config_gates, repo_root, optional=False)
        results.append(result)
        if result.exit_code != 0:
            overall_passed = False
            break
    for gate in optional or []:
        results.append(_run_gate(gate, config_gates, repo_root, optional=True))
    return results, overall_passed


def _run_gate(
    gate: str, config_gates: dict[str, str], repo_root: str, optional: bool = False
) -> GateResult:
    """Execute a configured gate command in repo_root."""
    if gate not in config_gates:
        raise GateConfigError(f"Gate '{gate}' not configured in governor.yaml")
    cmd = config_gates[gate]
    proc = subprocess.run(
        cmd,
        shell=True,
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    return GateResult(
        name=gate,
        command=cmd,
        exit_code=proc.returncode,
        stdout=proc.stdout,
        stderr=proc.stderr,
        optional=optional,
    )
