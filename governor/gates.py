from __future__ import annotations

import dataclasses
import subprocess
from typing import Dict, List, Tuple


@dataclasses.dataclass
class GateResult:
    name: str
    command: str
    exit_code: int
    stdout: str
    stderr: str

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


class GateConfigError(RuntimeError):
    pass


def run_gates(required: List[str], config_gates: Dict[str, str], repo_root: str = ".") -> Tuple[List[GateResult], bool]:
    results: List[GateResult] = []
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
    return results, overall_passed
