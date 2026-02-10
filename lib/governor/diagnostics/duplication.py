from __future__ import annotations

import ast
import hashlib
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


@dataclass(frozen=True)
class _FunctionInfo:
    fingerprint: str
    path: str
    qualname: str
    lineno: int
    end_lineno: int
    touched: bool


def _normalize_text(content: str) -> str:
    lines = [line.rstrip() for line in content.splitlines()]
    return "\n".join(lines).strip()


def _hash_text(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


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


def _base_block_fingerprints(base_snapshot: dict[str, str], min_lines: int) -> dict[str, _Block]:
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
    return base_fingerprints


def _added_blocks(snapshot: dict[str, str], diff: DiffSummary, min_lines: int) -> list[_Block]:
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
    return added_blocks


def _duplication_diagnostics(
    added_blocks: list[_Block],
    base_fingerprints: dict[str, _Block],
    max_occ: int,
    severity: str,
) -> list[Diagnostic]:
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


def _fingerprints_by_file(snapshot: dict[str, str], min_lines: int) -> dict[str, list[str]]:
    by_fingerprint: dict[str, list[str]] = {}
    for path in sorted(snapshot):
        content = snapshot[path]
        lines = content.splitlines()
        if len(lines) < min_lines:
            continue
        normalized = _normalize_text(content)
        if not normalized:
            continue
        fingerprint = _hash_text(normalized)
        by_fingerprint.setdefault(fingerprint, []).append(path)
    return by_fingerprint


def _changed_dirs(changed_files: list[str]) -> set[str]:
    dirs: set[str] = set()
    for path in changed_files:
        parts = path.split("/")
        for idx in range(1, len(parts)):
            dirs.add("/".join(parts[:idx]))
    return dirs


def _directory_fingerprints(file_hashes: dict[str, str], min_files: int) -> dict[str, str]:
    dir_entries: dict[str, list[tuple[str, str]]] = {}
    for path, file_hash in file_hashes.items():
        parts = path.split("/")
        for idx in range(1, len(parts)):
            dir_path = "/".join(parts[:idx])
            rel_path = "/".join(parts[idx:])
            dir_entries.setdefault(dir_path, []).append((rel_path, file_hash))

    fingerprints: dict[str, str] = {}
    for dir_path, entries in dir_entries.items():
        if len(entries) < min_files:
            continue
        entries_sorted = sorted(entries)
        payload = "|".join(f"{rel}:{file_hash}" for rel, file_hash in entries_sorted)
        fingerprints[dir_path] = _hash_text(payload)
    return fingerprints


def _function_fingerprints(
    snapshot: dict[str, str], diff: DiffSummary, min_lines: int
) -> list[_FunctionInfo]:
    functions: list[_FunctionInfo] = []

    class _FunctionVisitor(ast.NodeVisitor):
        def __init__(self, path: str, changed: set[int], minimum: int) -> None:
            self.path = path
            self.changed_lines = changed
            self.min_lines = minimum
            self.stack: list[str] = []
            self.found: list[_FunctionInfo] = []

        def visit_ClassDef(self, node: ast.ClassDef) -> None:  # noqa: N802
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
            self._handle(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
            self._handle(node)

        def _handle(self, node: ast.AST) -> None:
            end_line = getattr(node, "end_lineno", None)
            if end_line is None:
                return
            length = end_line - node.lineno + 1
            if length < self.min_lines:
                return
            body_nodes = list(getattr(node, "body", []))
            if body_nodes and isinstance(body_nodes[0], ast.Expr):
                value = getattr(body_nodes[0], "value", None)
                if isinstance(value, ast.Constant) and isinstance(value.value, str):
                    body_nodes = body_nodes[1:]
            body_dump = ast.dump(
                ast.Module(body=body_nodes, type_ignores=[]),
                include_attributes=False,
            )
            fingerprint = _hash_text(body_dump)
            qualname = ".".join([*self.stack, getattr(node, "name", "<fn>")])
            touched = False
            if self.changed_lines:
                for line_no in self.changed_lines:
                    if node.lineno <= line_no <= end_line:
                        touched = True
                        break
            self.found.append(
                _FunctionInfo(
                    fingerprint=fingerprint,
                    path=self.path,
                    qualname=qualname,
                    lineno=getattr(node, "lineno", 1),
                    end_lineno=end_line,
                    touched=touched,
                )
            )

    for path in sorted(snapshot):
        content = snapshot[path]
        if not path.endswith(".py"):
            continue
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        visitor = _FunctionVisitor(path, diff.added_lines.get(path, set()), min_lines)
        visitor.visit(tree)
        functions.extend(visitor.found)
    return functions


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
    base_fingerprints = _base_block_fingerprints(base_snapshot, min_lines)
    added_blocks = _added_blocks(snapshot, diff, min_lines)
    return _duplication_diagnostics(added_blocks, base_fingerprints, max_occ, severity)


def collect_duplicate_file_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate files introduced in the diff."""
    min_lines = int(settings.get("min_lines", 5))
    severity = str(settings.get("severity", "warn"))

    head_map = _fingerprints_by_file(snapshot, min_lines)
    base_map = _fingerprints_by_file(base_snapshot, min_lines)

    diagnostics: list[Diagnostic] = []
    for fingerprint, paths in sorted(head_map.items()):
        if len(paths) < 2:
            continue
        base_paths = set(base_map.get(fingerprint, []))
        head_paths = sorted(paths)
        if base_paths and set(head_paths).issubset(base_paths):
            continue
        if not any(path in diff.changed_files for path in head_paths):
            continue
        primary = next((path for path in head_paths if path in diff.changed_files), head_paths[0])
        other = next(path for path in head_paths if path != primary)
        diagnostics.append(
            Diagnostic(
                code="GOV_DUPLICATE_FILE",
                severity=severity,
                category="maintainability",
                message=f"Duplicate file content: {primary} matches {other}",
                fix="Remove the duplicate file or share it via import/reference.",
                location=DiagnosticLocation(path=primary, line=1, column=1),
                evidence=["duplicate_file"],
            )
        )
    return diagnostics


def collect_duplicate_function_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate function bodies introduced in the diff."""
    min_lines = int(settings.get("min_lines", 4))
    severity = str(settings.get("severity", "warn"))

    head_functions = _function_fingerprints(snapshot, diff, min_lines)
    base_functions = _function_fingerprints(base_snapshot, diff, min_lines)

    head_map: dict[str, list[_FunctionInfo]] = {}
    for fn in head_functions:
        head_map.setdefault(fn.fingerprint, []).append(fn)

    base_map: dict[str, list[_FunctionInfo]] = {}
    for fn in base_functions:
        base_map.setdefault(fn.fingerprint, []).append(fn)

    diagnostics: list[Diagnostic] = []
    for fingerprint, funcs in sorted(head_map.items()):
        if len(funcs) < 2:
            continue
        base_funcs = base_map.get(fingerprint, [])
        if len(base_funcs) >= 2:
            base_keys = {(fn.path, fn.qualname) for fn in base_funcs}
            head_keys = {(fn.path, fn.qualname) for fn in funcs}
            if head_keys.issubset(base_keys):
                continue
        if not any(fn.touched for fn in funcs):
            continue
        primary = next(fn for fn in funcs if fn.touched)
        other = next(fn for fn in funcs if fn is not primary)
        diagnostics.append(
            Diagnostic(
                code="GOV_DUPLICATE_FUNCTION",
                severity=severity,
                category="maintainability",
                message=(
                    f"Duplicate function body: {primary.qualname} matches "
                    f"{other.qualname} in {other.path}"
                ),
                fix="Extract shared logic into a helper to avoid duplication.",
                location=DiagnosticLocation(path=primary.path, line=primary.lineno, column=1),
                evidence=["duplicate_function"],
            )
        )
    return diagnostics


def collect_duplicate_folder_diagnostics(
    snapshot: dict[str, str],
    base_snapshot: dict[str, str],
    diff: DiffSummary,
    settings: dict[str, Any],
) -> list[Diagnostic]:
    """Detect duplicate folders introduced in the diff."""
    min_files = int(settings.get("min_files", 2))
    severity = str(settings.get("severity", "warn"))

    file_hashes: dict[str, str] = {}
    for path in sorted(snapshot):
        normalized = _normalize_text(snapshot[path])
        if not normalized:
            continue
        file_hashes[path] = _hash_text(normalized)

    base_file_hashes: dict[str, str] = {}
    for path in sorted(base_snapshot):
        normalized = _normalize_text(base_snapshot[path])
        if not normalized:
            continue
        base_file_hashes[path] = _hash_text(normalized)

    head_dirs = _directory_fingerprints(file_hashes, min_files)
    base_dirs = _directory_fingerprints(base_file_hashes, min_files)
    changed_dirs = _changed_dirs(diff.changed_files)

    by_fingerprint: dict[str, list[str]] = {}
    for dir_path, fingerprint in head_dirs.items():
        by_fingerprint.setdefault(fingerprint, []).append(dir_path)

    diagnostics: list[Diagnostic] = []
    for fingerprint, dirs in sorted(by_fingerprint.items()):
        if len(dirs) < 2:
            continue
        base_dirs_for_fp = {d for d, fp in base_dirs.items() if fp == fingerprint}
        head_dirs_sorted = sorted(dirs)
        if base_dirs_for_fp and set(head_dirs_sorted).issubset(base_dirs_for_fp):
            continue
        if not any(dir_path in changed_dirs for dir_path in head_dirs_sorted):
            continue
        primary = next(
            (dir_path for dir_path in head_dirs_sorted if dir_path in changed_dirs),
            head_dirs_sorted[0],
        )
        other = next(dir_path for dir_path in head_dirs_sorted if dir_path != primary)
        diagnostics.append(
            Diagnostic(
                code="GOV_DUPLICATE_FOLDER",
                severity=severity,
                category="maintainability",
                message=f"Duplicate folder content: {primary} matches {other}",
                fix="Remove or consolidate the duplicated folder contents.",
                location=DiagnosticLocation(path=primary, line=1, column=1),
                evidence=["duplicate_folder"],
            )
        )
    return diagnostics
