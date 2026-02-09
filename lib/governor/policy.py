from __future__ import annotations

import ast
import dataclasses
import os

from .config import Config
from .diff import DiffResult
from .tasks import Task


@dataclasses.dataclass
class PolicyResult:
    """Outcome of policy evaluation."""

    passed: bool
    reasons: list[str]
    warnings: list[str]

    def to_dict(self) -> dict:
        """Convert PolicyResult to serializable dict."""
        return {"passed": self.passed, "reasons": self.reasons, "warnings": self.warnings}


def _within_allowed(path: str, allowed_prefixes: list[str]) -> bool:
    """Return True if path is within an allowed prefix."""
    if not allowed_prefixes:
        return True
    return any(path == p or path.startswith(p.rstrip("/") + "/") for p in allowed_prefixes)


def _matches_forbidden(path: str, forbidden: list[str]) -> bool:
    """Return True if path matches a forbidden prefix."""
    return any(path == f or path.startswith(f.rstrip("/") + "/") for f in forbidden)


def evaluate_policy(
    task: Task, diff: DiffResult, config: Config, repo_root: str = "."
) -> PolicyResult:
    """Evaluate policy and return pass/fail with reasons and warnings."""
    reasons: list[str] = []
    warnings: list[str] = []
    effective_max_fn = (
        task.max_function_lines
        if task.max_function_lines is not None
        else config.max_function_lines
    )

    for path in diff.changed_files:
        if not _within_allowed(path, task.allowed_paths):
            reasons.append(f"Path not allowed: {path}")
        if _matches_forbidden(path, task.forbidden_paths):
            reasons.append(f"Path forbidden: {path}")

    if len(diff.changed_files) > config.max_files_changed:
        reasons.append(
            f"Too many files changed: {len(diff.changed_files)} > {config.max_files_changed}"
        )

    if diff.total_lines > config.max_lines_changed:
        reasons.append(f"Too many lines changed: {diff.total_lines} > {config.max_lines_changed}")

    if effective_max_fn is not None:
        _append_with_severity(
            _check_function_lengths(diff, effective_max_fn, repo_root), reasons, warnings
        )

    _append_docstring_checks(task, diff, config, repo_root, reasons, warnings)
    _append_comment_ratio(task, diff, config, repo_root, reasons, warnings)
    _append_unused_functions(diff, config, repo_root, reasons, warnings)
    _append_unused_files(diff, config, repo_root, reasons, warnings)

    return PolicyResult(passed=len(reasons) == 0, reasons=reasons, warnings=warnings)


def _check_function_lengths(diff: DiffResult, max_lines: int, repo_root: str) -> list[str]:
    """Collect reasons for functions exceeding max_lines in changed Python files."""
    reasons: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py"):
            continue
        try:
            with open(os.path.join(repo_root, path), encoding="utf-8") as f:
                source = f.read()
        except FileNotFoundError:
            continue
        try:
            tree = ast.parse(source, filename=path)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                if not hasattr(node, "end_lineno") or node.end_lineno is None:
                    continue
                length = node.end_lineno - node.lineno + 1
                if length <= max_lines:
                    continue
                func_name = getattr(node, "name", "<anonymous>")
                reasons.append(
                    "Function too long "
                    f"({length} > {max_lines}): {path}::{func_name} "
                    f"lines {node.lineno}-{node.end_lineno}"
                )
    return reasons


def _append_with_severity(
    findings: list[str], errors: list[str], warnings: list[str], severity: str | None = "fail"
) -> None:
    """Route findings to errors or warnings based on severity."""
    if not findings:
        return
    if severity == "warn":
        warnings.extend(findings)
    else:
        errors.extend(findings)


def _append_docstring_checks(
    task: Task,
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Record missing docstrings when docstring_required is enabled."""
    if not config.docstring_required:
        return
    findings: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py"):
            continue
        file_path = os.path.join(repo_root, path)
        try:
            with open(file_path, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source, filename=path)
        except (FileNotFoundError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and not ast.get_docstring(
                node, clean=False
            ):
                func_name = getattr(node, "name", "<anonymous>")
                findings.append(f"Missing docstring: {path}::{func_name}")
    _append_with_severity(findings, errors, warnings, config.docstring_severity)


def _append_comment_ratio(
    task: Task,
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Record files with insufficient comment ratio when configured."""
    if config.min_comment_ratio is None:
        return
    findings: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py"):
            continue
        file_path = os.path.join(repo_root, path)
        try:
            with open(file_path, encoding="utf-8") as f:
                source = f.read()
        except FileNotFoundError:
            continue
        ratio = _comment_ratio(source)
        if ratio is None:
            continue
        if ratio < config.min_comment_ratio:
            findings.append(f"Low comment ratio ({ratio:.2f} < {config.min_comment_ratio}): {path}")
    _append_with_severity(findings, errors, warnings, config.comment_ratio_severity)


def _comment_ratio(source: str) -> float | None:
    """Compute comment-to-code ratio for a source string."""
    import tokenize
    from io import StringIO

    comment_lines = 0
    code_lines = 0
    try:
        for tok in tokenize.generate_tokens(StringIO(source).readline):
            if tok.type == tokenize.COMMENT:
                comment_lines += 1
            elif tok.type in (tokenize.NL, tokenize.NEWLINE):
                continue
            elif tok.type not in (tokenize.INDENT, tokenize.DEDENT):
                code_lines += 1
    except tokenize.TokenError:
        return None
    return comment_lines / max(1, code_lines)


def _append_unused_functions(
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Record unused functions (heuristic) in changed files when enabled."""
    if not config.detect_unused_functions:
        return
    findings: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py"):
            continue
        file_path = os.path.join(repo_root, path)
        try:
            with open(file_path, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source, filename=path)
        except (FileNotFoundError, SyntaxError):
            continue
        func_names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
        for name in func_names:
            if _is_unused_symbol(name, file_path, repo_root):
                findings.append(f"Unused function: {path}::{name}")
    _append_with_severity(findings, errors, warnings, config.unused_function_severity)


def _append_unused_files(
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Record unused files (heuristic) in changed files when enabled."""
    if not config.detect_unused_files:
        return
    findings: list[str] = []
    for path in diff.changed_files:
        if not path.endswith(".py") or path.endswith("__init__.py"):
            continue
        file_path = os.path.join(repo_root, path)
        base = os.path.splitext(os.path.basename(path))[0]
        if _is_file_unused(base, file_path, repo_root):
            findings.append(f"Possibly unused file: {path}")
    _append_with_severity(findings, errors, warnings, config.unused_file_severity)


def _is_unused_symbol(name: str, file_path: str, repo_root: str) -> bool:
    """Heuristic: symbol unused if its name occurs only once across repo files."""
    count = 0
    for root, _dirs, files in os.walk(repo_root):
        for fname in files:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(root, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    text = f.read()
            except FileNotFoundError:
                continue
            count += text.count(name)
            if count > 1:
                return False
    return True


def _is_file_unused(stem: str, file_path: str, repo_root: str) -> bool:
    """Heuristic: file unused if its stem occurs only once across repo files."""
    count = 0
    for root, _dirs, files in os.walk(repo_root):
        for fname in files:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(root, fname)
            try:
                with open(fpath, encoding="utf-8") as f:
                    text = f.read()
            except FileNotFoundError:
                continue
            count += text.count(stem)
            if count > 1:
                return False
    return True
