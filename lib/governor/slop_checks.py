from __future__ import annotations

import ast
import os
import re
from dataclasses import dataclass
from typing import Any

from .diff import DiffResult

TODO_MARKERS = ("TODO", "FIXME", "XXX")
COMMENTED_CODE_RE = re.compile(
    r"^(def|class|import|from|if|for|while|return|raise|with|try|except|elif|else|assert)\b"
)


@dataclass(frozen=True)
class BlockMatch:
    """A normalized block of changed lines for duplication checks."""

    fingerprint: str
    path: str
    start_line: int
    line_count: int


def is_test_path(path: str) -> bool:
    """Return True if the path refers to a test file."""
    parts = os.path.normpath(path).split(os.sep)
    if "tests" in parts:
        return True
    return os.path.basename(path).startswith("test_")


def changed_python_files(diff: DiffResult) -> list[str]:
    """Return changed Python file paths."""
    return [path for path in diff.changed_files if path.endswith(".py")]


def _read_lines(repo_root: str, path: str) -> list[str] | None:
    """Read a file and return its lines."""
    try:
        with open(os.path.join(repo_root, path), encoding="utf-8") as f:
            return f.read().splitlines()
    except (FileNotFoundError, UnicodeDecodeError):
        return None


def _parse_tree(source: str, path: str) -> ast.Module | None:
    """Parse Python source into an AST module."""
    try:
        return ast.parse(source, filename=path)
    except SyntaxError:
        return None


def _load_tree(repo_root: str, path: str) -> ast.Module | None:
    """Load and parse a Python file from the repo."""
    lines = _read_lines(repo_root, path)
    if lines is None:
        return None
    return _parse_tree("\n".join(lines), path)


def _changed_lines(diff: DiffResult, path: str) -> list[int]:
    """Return sorted changed line numbers for a path."""
    return sorted(diff.changed_lines.get(path, set()))


def iter_changed_lines(diff: DiffResult, repo_root: str, path: str) -> list[tuple[int, str]]:
    """Return changed line numbers and contents for a file."""
    lines = _read_lines(repo_root, path)
    if lines is None:
        return []
    results: list[tuple[int, str]] = []
    for line_no in _changed_lines(diff, path):
        if 1 <= line_no <= len(lines):
            results.append((line_no, lines[line_no - 1]))
    return results


def _public_name(name: str) -> bool:
    """Return True for public symbol names."""
    return not name.startswith("_")


def _missing_type_hints(node: ast.FunctionDef | ast.AsyncFunctionDef) -> list[str]:
    """Return missing type-hint components for a function."""
    missing: list[str] = []
    args = node.args
    for arg in args.posonlyargs + args.args + args.kwonlyargs:
        if arg.arg in ("self", "cls"):
            continue
        if arg.annotation is None:
            missing.append(arg.arg)
    for arg in [args.vararg, args.kwarg]:
        if arg is not None and arg.annotation is None:
            missing.append(arg.arg)
    if node.returns is None:
        missing.append("return")
    return missing


def _collect_public_symbols(
    tree: ast.Module, changed_lines: set[int]
) -> list[tuple[str, ast.AST, str]]:
    """Collect public symbols with changed definitions."""
    symbols: list[tuple[str, ast.AST, str]] = []
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and _public_name(node.name):
            if node.lineno in changed_lines:
                symbols.append((node.name, node, "class"))
            for child in node.body:
                if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef) and _public_name(
                    child.name
                ):
                    if child.lineno in changed_lines:
                        symbols.append((f"{node.name}.{child.name}", child, "function"))
        elif isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and _public_name(node.name):
            if node.lineno in changed_lines:
                symbols.append((node.name, node, "function"))
    return symbols


def public_symbol_issues(
    diff: DiffResult, repo_root: str, settings: dict[str, Any] | None = None
) -> list[str]:
    """Validate docstrings and type hints for new public symbols."""
    settings = settings or {}
    require_docstring = settings.get("require_docstring", True)
    require_type_hints = settings.get("require_type_hints", True)
    require_tests = settings.get("require_tests", True)
    include_tests = settings.get("include_tests", False)

    issues: list[str] = []
    public_symbols_found = False
    tests_changed = any(is_test_path(path) for path in diff.changed_files)

    for path in changed_python_files(diff):
        if not include_tests and is_test_path(path):
            continue
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        changed = set(diff.changed_lines.get(path, set()))
        symbols = _collect_public_symbols(tree, changed)
        if symbols and not is_test_path(path):
            public_symbols_found = True
        for name, node, kind in symbols:
            if kind == "class":
                if require_docstring and not ast.get_docstring(node, clean=False):
                    issues.append(f"Public class missing docstring: {path}::{name}")
                continue
            if require_docstring and not ast.get_docstring(node, clean=False):
                issues.append(f"Public function missing docstring: {path}::{name}")
            if require_type_hints:
                missing = _missing_type_hints(node)
                if missing:
                    issues.append(
                        f"Public function missing type hints ({', '.join(missing)}): {path}::{name}"
                    )

    if require_tests and public_symbols_found and not tests_changed:
        issues.append("New public symbols require tests; no files under tests/ changed.")

    return issues


def _bool_setting(settings: dict[str, Any], key: str, default: bool) -> bool:
    """Return boolean setting with a default."""
    if key not in settings:
        return default
    value = settings.get(key)
    return default if value is None else bool(value)


def _int_setting(settings: dict[str, Any], key: str, default: int) -> int:
    """Return integer setting with a default."""
    value = settings.get(key)
    if value is None:
        return default
    if isinstance(value, bool):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _line_has_marker(line: str, markers: tuple[str, ...]) -> str | None:
    """Return the marker found in a line, if any."""
    upper = line.upper()
    for marker in markers:
        if marker in upper:
            return marker
    return None


def _todo_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect TODO/FIXME/XXX markers on changed lines."""
    issues: list[str] = []
    for path in diff.changed_files:
        for line_no, line in iter_changed_lines(diff, repo_root, path):
            marker = _line_has_marker(line, TODO_MARKERS)
            if marker:
                issues.append(f"Junk marker {marker} in {path}:{line_no}")
    return issues


def _debug_print_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect debug print statements on changed lines."""
    issues: list[str] = []
    for path in changed_python_files(diff):
        for line_no, line in iter_changed_lines(diff, repo_root, path):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                continue
            if stripped.startswith(("print(", "pprint(", "breakpoint(")):
                issues.append(f"Debug print in {path}:{line_no}")
    return issues


def _commented_code_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect commented-out code on changed lines."""
    issues: list[str] = []
    for path in changed_python_files(diff):
        for line_no, line in iter_changed_lines(diff, repo_root, path):
            stripped = line.lstrip()
            if not stripped.startswith("#"):
                continue
            content = stripped.lstrip("#").strip()
            if content and COMMENTED_CODE_RE.match(content):
                issues.append(f"Commented-out code in {path}:{line_no}")
    return issues


def _normalize_line(line: str) -> str:
    """Normalize a line for block hashing."""
    return " ".join(line.strip().split())


def _block_entries(
    path: str, lines: list[str], changed_lines: list[int], min_lines: int
) -> list[BlockMatch]:
    """Collect normalized block entries from changed lines."""
    blocks: list[BlockMatch] = []
    current: list[str] = []
    start_line = None
    prev_line = None
    for line_no in changed_lines:
        if not (1 <= line_no <= len(lines)):
            continue
        if prev_line is None or line_no == prev_line + 1:
            if start_line is None:
                start_line = line_no
            current.append(lines[line_no - 1])
        else:
            blocks.extend(_finalize_block(path, start_line, current, min_lines))
            current = [lines[line_no - 1]]
            start_line = line_no
        prev_line = line_no
    blocks.extend(_finalize_block(path, start_line, current, min_lines))
    return blocks


def _finalize_block(
    path: str, start_line: int | None, lines: list[str], min_lines: int
) -> list[BlockMatch]:
    """Build a block entry if it meets the minimum line threshold."""
    if start_line is None:
        return []
    normalized = [_normalize_line(line) for line in lines]
    normalized = [line for line in normalized if line]
    if len(normalized) < min_lines:
        return []
    fingerprint = "\n".join(normalized)
    return [
        BlockMatch(
            fingerprint=fingerprint,
            path=path,
            start_line=start_line,
            line_count=len(normalized),
        )
    ]


def _duplicate_block_issues(
    diff: DiffResult, repo_root: str, min_lines: int, max_occurrences: int
) -> list[str]:
    """Detect duplicate changed blocks across the diff."""
    issues: list[str] = []
    blocks: dict[str, list[BlockMatch]] = {}
    for path in changed_python_files(diff):
        lines = _read_lines(repo_root, path)
        if lines is None:
            continue
        entries = _block_entries(path, lines, _changed_lines(diff, path), min_lines)
        for entry in entries:
            blocks.setdefault(entry.fingerprint, []).append(entry)
    for entries in blocks.values():
        if len(entries) > max_occurrences:
            first, second = entries[0], entries[1]
            issues.append(
                "Duplicate added block "
                f"({first.line_count} lines) in {first.path}:{first.start_line} "
                f"and {second.path}:{second.start_line}"
            )
    return issues


def slop_diff_issues(
    diff: DiffResult, repo_root: str, settings: dict[str, Any] | None = None
) -> list[str]:
    """Run diff-scoped slop heuristics and return issues."""
    settings = settings or {}
    issues: list[str] = []
    if _bool_setting(settings, "forbid_todos", True):
        issues.extend(_todo_issues(diff, repo_root))
    if _bool_setting(settings, "forbid_debug_prints", True):
        issues.extend(_debug_print_issues(diff, repo_root))
    if _bool_setting(settings, "forbid_commented_code", True):
        issues.extend(_commented_code_issues(diff, repo_root))
    min_lines = _int_setting(settings, "duplicate_block_min_lines", 4)
    max_occ = _int_setting(settings, "duplicate_block_max_occurrences", 1)
    issues.extend(_duplicate_block_issues(diff, repo_root, min_lines, max_occ))
    return issues
