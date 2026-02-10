from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticLocation
from governor.diff import DiffSummary


@dataclass(frozen=True)
class _Block:
    fingerprint: str
    path: str
    start_line: int
    line_count: int


def _normalize_line(line: str) -> str:
    return " ".join(line.strip().split())


def _extract_blocks(lines: list[str], line_numbers: list[int], min_lines: int) -> list[_Block]:
    blocks: list[_Block] = []
    current: list[str] = []
    start_line = None
    prev_line = None
    for line_no in line_numbers:
        if not (1 <= line_no <= len(lines)):
            continue
        if prev_line is None or line_no == prev_line + 1:
            if start_line is None:
                start_line = line_no
            current.append(lines[line_no - 1])
        else:
            blocks.extend(_finalize_block(start_line, current, min_lines))
            current = [lines[line_no - 1]]
            start_line = line_no
        prev_line = line_no
    blocks.extend(_finalize_block(start_line, current, min_lines))
    return blocks


def _finalize_block(start_line: int | None, lines: list[str], min_lines: int) -> list[_Block]:
    if start_line is None:
        return []
    normalized = [_normalize_line(line) for line in lines]
    normalized = [line for line in normalized if line]
    if len(normalized) < min_lines:
        return []
    fingerprint = "\n".join(normalized)
    return [
        _Block(
            fingerprint=fingerprint,
            path="",
            start_line=start_line,
            line_count=len(normalized),
        )
    ]


def collect_duplication_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate blocks introduced in the diff."""
    min_lines = int(settings.get("min_lines", 4))
    max_occ = int(settings.get("max_occurrences", 1))
    severity = str(settings.get("severity", "warn"))

    base_fingerprints: dict[str, _Block] = {}
    for path in sorted(base_snapshot):
        content = base_snapshot[path]
        lines = content.splitlines()
        if len(lines) < min_lines:
            continue
        for start in range(1, len(lines) - min_lines + 2):
            block_lines = lines[start - 1 : start - 1 + min_lines]
            normalized = [_normalize_line(line) for line in block_lines]
            normalized = [line for line in normalized if line]
            if len(normalized) < min_lines:
                continue
            fingerprint = "\n".join(normalized)
            if fingerprint not in base_fingerprints:
                base_fingerprints[fingerprint] = _Block(
                    fingerprint=fingerprint,
                    path=path,
                    start_line=start,
                    line_count=min_lines,
                )

    added_blocks: list[_Block] = []
    for path in sorted(snapshot):
        content = snapshot[path]
        if path not in diff.added_lines:
            continue
        lines = content.splitlines()
        line_numbers = sorted(diff.added_lines.get(path, set()))
        for block in _extract_blocks(lines, line_numbers, min_lines):
            added_blocks.append(
                _Block(
                    fingerprint=block.fingerprint,
                    path=path,
                    start_line=block.start_line,
                    line_count=block.line_count,
                )
            )

    diagnostics: list[Diagnostic] = []

    by_fingerprint: dict[str, list[_Block]] = {}
    for block in added_blocks:
        by_fingerprint.setdefault(block.fingerprint, []).append(block)

    for fingerprint, blocks in by_fingerprint.items():
        if len(blocks) > max_occ:
            first, second = blocks[0], blocks[1]
            diagnostics.append(
                Diagnostic(
                    code="GOV_DUPLICATION",
                    severity=severity,
                    category="maintainability",
                    message=(
                        f"Duplicate block introduced at {first.path}:{first.start_line} "
                        f"and {second.path}:{second.start_line}"
                    ),
                    fix="Consider factoring the duplicated logic into a shared helper.",
                    location=DiagnosticLocation(path=first.path, line=first.start_line, column=1),
                    evidence=["duplication"],
                )
            )
            continue
        if fingerprint in base_fingerprints:
            base_block = base_fingerprints[fingerprint]
            block = blocks[0]
            diagnostics.append(
                Diagnostic(
                    code="GOV_DUPLICATION",
                    severity=severity,
                    category="maintainability",
                    message=(
                        f"Duplicate block introduced at {block.path}:{block.start_line} "
                        f"matches {base_block.path}:{base_block.start_line}"
                    ),
                    fix="Consider factoring the duplicated logic into a shared helper.",
                    location=DiagnosticLocation(path=block.path, line=block.start_line, column=1),
                    evidence=["duplication"],
                )
            )
    return diagnostics
