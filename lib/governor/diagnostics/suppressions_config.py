"""Config-file suppression diagnostics."""

from __future__ import annotations

from governor.diagnostics.model import Diagnostic, DiagnosticLocation


def _justified(line: str, token: str) -> bool:
    return token in line


def _config_suppression_diagnostics(
    path: str,
    lines: list[str],
    added: set[int],
    severity: str,
    require_justification: bool,
    token: str,
) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    for line_no in sorted(added):
        if not (1 <= line_no <= len(lines)):
            continue
        line = lines[line_no - 1]
        lowered = line.replace(" ", "").lower()
        if (
            ("ignore" in lowered or "per-file-ignores" in lowered)
            and require_justification
            and not _justified(line, token)
        ):
            diagnostics.append(
                Diagnostic(
                    code="GOV_SUPPRESSION_CONFIG",
                    severity=severity,
                    category="suppressions",
                    message="New Ruff ignore configuration without justification",
                    fix=f"Document the reason in-line using '{token}'.",
                    location=DiagnosticLocation(path=path, line=line_no, column=1),
                    evidence=["suppression"],
                )
            )
    return diagnostics


def scan_config_suppressions(
    snapshot: dict[str, str],
    added_lines: dict[str, set[int]],
    severity: str,
    require_justification: bool,
    token: str,
) -> list[Diagnostic]:
    """Detect newly added suppression config lines lacking justification."""
    diagnostics: list[Diagnostic] = []
    for path in sorted(snapshot):
        if not path.endswith("pyproject.toml") and not path.endswith("ruff.toml"):
            continue
        added = added_lines.get(path, set())
        if not added:
            continue
        lines = snapshot[path].splitlines()
        diagnostics.extend(
            _config_suppression_diagnostics(
                path,
                lines,
                added,
                severity,
                require_justification,
                token,
            )
        )
    return diagnostics
