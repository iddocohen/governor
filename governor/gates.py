from __future__ import annotations

import dataclasses
import subprocess


@dataclasses.dataclass
class GateResult:
    name: str
    command: str
    exit_code: int
    stdout: str
    stderr: str
    optional: bool = False

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


class GateConfigError(RuntimeError):
    pass


def run_gates(
    required: list[str],
    config_gates: dict[str, str],
    repo_root: str = ".",
    optional: list[str] | None = None,
) -> tuple[list[GateResult], bool]:
    results: list[GateResult] = []
    overall_passed = True
    for gate in required:
        if gate not in config_gates:
            raise GateConfigError(f"Gate '{gate}' not configured in governor.yaml")
        cmd = config_gates[gate]
        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        result = GateResult(
            name=gate,
            command=cmd,
            exit_code=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
        )
        results.append(result)
        if proc.returncode != 0:
            overall_passed = False
            break
    for gate in optional or []:
        if gate not in config_gates:
            raise GateConfigError(f"Gate '{gate}' not configured in governor.yaml")
        cmd = config_gates[gate]
        proc = subprocess.run(
            cmd,
            shell=True,
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        results.append(
            GateResult(
                name=gate,
                command=cmd,
                exit_code=proc.returncode,
                stdout=proc.stdout,
                stderr=proc.stderr,
                optional=True,
            )
        )
    return results, overall_passed
