from __future__ import annotations

import ast
import dataclasses
import hashlib
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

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


def _effective_limit(task_value: int | None, config_value: int | None) -> int | None:
    """Return a task override when present, otherwise the config value."""
    return config_value if task_value is None else task_value


def _policy_limits(task: Task, config: Config) -> dict[str, int | None]:
    """Compute effective diff budgets for policy checks."""
    return {
        "max_files_changed": _effective_limit(task.max_files_changed, config.max_files_changed),
        "max_lines_changed": _effective_limit(task.max_lines_changed, config.max_lines_changed),
        "max_lines_added": _effective_limit(task.max_lines_added, config.max_lines_added),
        "max_lines_removed": _effective_limit(task.max_lines_removed, config.max_lines_removed),
    }


def _append_path_violations(task: Task, diff: DiffResult, reasons: list[str]) -> None:
    """Append path allow/deny violations."""
    for path in diff.changed_files:
        if not _within_allowed(path, task.allowed_paths):
            reasons.append(f"Path not allowed: {path}")
        if _matches_forbidden(path, task.forbidden_paths):
            reasons.append(f"Path forbidden: {path}")


def _append_diff_budget_violations(
    diff: DiffResult, limits: dict[str, int | None], reasons: list[str]
) -> None:
    """Append diff size violations based on configured limits."""
    max_files_changed = limits["max_files_changed"]
    max_lines_changed = limits["max_lines_changed"]
    max_lines_added = limits["max_lines_added"]
    max_lines_removed = limits["max_lines_removed"]

    if max_files_changed is not None:
        if len(diff.changed_files) > max_files_changed:
            reasons.append(
                f"Too many files changed: {len(diff.changed_files)} > {max_files_changed}"
            )

    if max_lines_changed is not None:
        if diff.total_lines > max_lines_changed:
            reasons.append(f"Too many lines changed: {diff.total_lines} > {max_lines_changed}")

    if max_lines_added is not None:
        if diff.total_added > max_lines_added:
            reasons.append(f"Too many lines added: {diff.total_added} > {max_lines_added}")

    if max_lines_removed is not None:
        if diff.total_removed > max_lines_removed:
            reasons.append(f"Too many lines removed: {diff.total_removed} > {max_lines_removed}")


def evaluate_policy(
    task: Task, diff: DiffResult, config: Config, repo_root: str = "."
) -> PolicyResult:
    """Evaluate policy and return pass/fail with reasons and warnings."""
    reasons: list[str] = []
    warnings: list[str] = []
    simplicity_config = dict(config.simplicity or {})
    effective_max_fn = (
        task.max_function_lines
        if task.max_function_lines is not None
        else config.max_function_lines
    )
    _append_path_violations(task, diff, reasons)
    _append_diff_budget_violations(diff, _policy_limits(task, config), reasons)

    if simplicity_config:
        simplicity_config.setdefault("max_function_lines", effective_max_fn)
        _append_simplicity_checks(diff, simplicity_config, repo_root, reasons, warnings)
    elif effective_max_fn is not None:
        _append_with_severity(
            _check_function_lengths(diff, effective_max_fn, repo_root), reasons, warnings
        )

    _append_docstring_checks(diff, config, repo_root, reasons, warnings)
    _append_comment_ratio(diff, config, repo_root, reasons, warnings)
    _append_unused_functions(diff, config, repo_root, reasons, warnings)
    _append_unused_files(diff, config, repo_root, reasons, warnings)
    _append_duplicate_files(diff, config, repo_root, reasons, warnings)
    _append_duplicate_functions(diff, config, repo_root, reasons, warnings)
    _append_duplicate_folders(diff, config, repo_root, reasons, warnings)

    return PolicyResult(passed=len(reasons) == 0, reasons=reasons, warnings=warnings)


def _iter_changed_python_paths(diff: DiffResult) -> list[str]:
    """Return changed Python file paths."""
    return [path for path in diff.changed_files if path.endswith(".py")]


def _read_text(repo_root: str, path: str) -> str | None:
    """Read a repo-relative file and return its contents."""
    try:
        with open(os.path.join(repo_root, path), encoding="utf-8") as f:
            return f.read()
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
    source = _read_text(repo_root, path)
    if source is None:
        return None
    return _parse_tree(source, path)


def _node_length(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int | None:
    """Return the function length in lines when available."""
    end_line = getattr(node, "end_lineno", None)
    if end_line is None:
        return None
    return end_line - node.lineno + 1


def _iter_function_defs(
    tree: ast.AST,
) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    """Collect function definitions from an AST."""
    return [
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]


def _long_function_reasons(tree: ast.AST, path: str, max_lines: int) -> list[str]:
    """Collect max-length findings for functions in a parsed tree."""
    reasons: list[str] = []
    for node in _iter_function_defs(tree):
        length = _node_length(node)
        if length is None or length <= max_lines:
            continue
        func_name = getattr(node, "name", "<anonymous>")
        reasons.append(
            "Function too long "
            f"({length} > {max_lines}): {path}::{func_name} "
            f"lines {node.lineno}-{node.end_lineno}"
        )
    return reasons


def _check_function_lengths(diff: DiffResult, max_lines: int, repo_root: str) -> list[str]:
    """Collect reasons for functions exceeding max_lines in changed Python files."""
    reasons: list[str] = []
    for path in _iter_changed_python_paths(diff):
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        reasons.extend(_long_function_reasons(tree, path, max_lines))
    return reasons


def _parse_simplicity_limits(
    simplicity: dict[str, object],
) -> tuple[dict[str, int | None], str, list[str]]:
    """Parse simplicity settings and return limits, severity, and errors."""
    errors: list[str] = []
    severity = str(simplicity.get("severity", "fail"))
    if severity not in ("warn", "fail"):
        errors.append(f"Invalid simplicity severity: {severity}")
        severity = "fail"

    def _parse_int(key: str, fallback: int | None = None) -> int | None:
        """Parse a non-negative integer simplicity setting."""
        raw = simplicity.get(key, fallback)
        if raw is None:
            return None
        if isinstance(raw, bool):
            errors.append(f"Invalid simplicity value for {key}: {raw}")
            return None
        value: int | None
        try:
            value = int(raw)
        except (TypeError, ValueError):
            errors.append(f"Invalid simplicity value for {key}: {raw}")
            value = None
        if value is not None and value < 0:
            errors.append(f"Invalid simplicity value for {key}: {value}")
            value = None
        return value

    limits = {
        "max_function_lines": _parse_int("max_function_lines"),
        "max_branches": _parse_int("max_branches"),
        "max_nesting": _parse_int("max_nesting"),
        "max_params": _parse_int("max_params"),
        "max_returns": _parse_int("max_returns"),
        "max_bool_ops": _parse_int("max_bool_ops"),
    }
    return limits, severity, errors


_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.While,
    ast.Try,
    ast.With,
    ast.Match,
    ast.AsyncFor,
    ast.AsyncWith,
)


class _FunctionMetrics(ast.NodeVisitor):
    """Collect simplicity metrics for a single function."""

    def __init__(self, root: ast.AST) -> None:
        """Initialize metric counters for a function."""
        self.root = root
        self.branch_count = 0
        self.max_nesting = 0
        self.return_count = 0
        self.bool_ops = 0
        self._depth = 0

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:  # noqa: N802
        """Visit the root function definition."""
        if node is self.root:
            self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:  # noqa: N802
        """Visit the root async function definition."""
        if node is self.root:
            self.generic_visit(node)

    def visit_Return(self, node: ast.Return) -> None:  # noqa: N802
        """Count return statements."""
        self.return_count += 1
        self.generic_visit(node)

    def visit_BoolOp(self, node: ast.BoolOp) -> None:  # noqa: N802
        """Count boolean operators."""
        self.bool_ops += max(0, len(node.values) - 1)
        self.generic_visit(node)

    def visit(self, node: ast.AST) -> None:  # noqa: A003
        """Skip nested function definitions."""
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node is not self.root:
            return
        super().visit(node)

    def _visit_branch(self, node: ast.AST) -> None:
        """Record a branch and update nesting depth."""
        self.branch_count += 1
        self._depth += 1
        self.max_nesting = max(self.max_nesting, self._depth)
        self.generic_visit(node)
        self._depth -= 1

    def visit_If(self, node: ast.If) -> None:  # noqa: N802
        """Handle if-statements."""
        self._visit_branch(node)

    def visit_For(self, node: ast.For) -> None:  # noqa: N802
        """Handle for-loops."""
        self._visit_branch(node)

    def visit_While(self, node: ast.While) -> None:  # noqa: N802
        """Handle while-loops."""
        self._visit_branch(node)

    def visit_Try(self, node: ast.Try) -> None:  # noqa: N802
        """Handle try blocks."""
        self._visit_branch(node)

    def visit_With(self, node: ast.With) -> None:  # noqa: N802
        """Handle with blocks."""
        self._visit_branch(node)

    def visit_Match(self, node: ast.Match) -> None:  # noqa: N802
        """Handle match statements."""
        self._visit_branch(node)

    def visit_AsyncFor(self, node: ast.AsyncFor) -> None:  # noqa: N802
        """Handle async for-loops."""
        self._visit_branch(node)

    def visit_AsyncWith(self, node: ast.AsyncWith) -> None:  # noqa: N802
        """Handle async with blocks."""
        self._visit_branch(node)


def _count_params(node: ast.AST) -> int:
    """Return the number of parameters in a function definition."""
    if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
        return 0
    args = node.args
    count = len(args.posonlyargs) + len(args.args) + len(args.kwonlyargs)
    if args.vararg is not None:
        count += 1
    if args.kwarg is not None:
        count += 1
    return count


def _append_limit(
    findings: list[str],
    label: str,
    value: int | None,
    limit: int | None,
    location: str,
) -> None:
    """Append a simplicity finding when a value exceeds its limit."""
    if limit is None or value is None:
        return
    if value > limit:
        findings.append(f"Simplicity {label} ({value} > {limit}): {location}")


def _simplicity_findings_for_node(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    path: str,
    limits: dict[str, int | None],
) -> list[str]:
    """Collect simplicity findings for a single function node."""
    findings: list[str] = []
    location = f"{path}::{node.name}"
    length = _node_length(node)
    _append_limit(
        findings, "max_function_lines", length, limits.get("max_function_lines"), location
    )
    params = _count_params(node)
    _append_limit(findings, "max_params", params, limits.get("max_params"), location)
    metrics = _FunctionMetrics(node)
    metrics.visit(node)
    _append_limit(
        findings, "max_branches", metrics.branch_count, limits.get("max_branches"), location
    )
    _append_limit(findings, "max_nesting", metrics.max_nesting, limits.get("max_nesting"), location)
    _append_limit(
        findings, "max_returns", metrics.return_count, limits.get("max_returns"), location
    )
    _append_limit(findings, "max_bool_ops", metrics.bool_ops, limits.get("max_bool_ops"), location)
    return findings


def _simplicity_findings_for_tree(
    tree: ast.AST, path: str, limits: dict[str, int | None]
) -> list[str]:
    """Collect simplicity findings for all functions in a parsed tree."""
    findings: list[str] = []
    for node in _iter_function_defs(tree):
        findings.extend(_simplicity_findings_for_node(node, path, limits))
    return findings


def _append_simplicity_checks(
    diff: DiffResult,
    simplicity: dict[str, object],
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Apply simplicity thresholds to changed Python files."""
    limits, severity, config_errors = _parse_simplicity_limits(simplicity)
    if config_errors:
        errors.extend(config_errors)
        return

    findings: list[str] = []
    for path in _iter_changed_python_paths(diff):
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        findings.extend(_simplicity_findings_for_tree(tree, path, limits))

    _append_with_severity(findings, errors, warnings, severity)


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
    for path in _iter_changed_python_paths(diff):
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        for node in _iter_function_defs(tree):
            if ast.get_docstring(node, clean=False):
                continue
            func_name = getattr(node, "name", "<anonymous>")
            findings.append(f"Missing docstring: {path}::{func_name}")
    _append_with_severity(findings, errors, warnings, config.docstring_severity)


def _append_comment_ratio(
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
    for path in _iter_changed_python_paths(diff):
        source = _read_text(repo_root, path)
        if source is None:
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
        tokens = tokenize.generate_tokens(StringIO(source).readline)
        for tok in tokens:
            tok_type = tok.type
            if tok_type == tokenize.COMMENT:
                comment_lines += 1
                continue
            if tok_type in (tokenize.NL, tokenize.NEWLINE):
                continue
            if tok_type in (tokenize.INDENT, tokenize.DEDENT):
                continue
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
    for path in _iter_changed_python_paths(diff):
        if _is_test_path(path):
            continue
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        for name in _module_function_names(tree):
            if _is_unused_symbol(name, repo_root):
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
    for path in _iter_changed_python_paths(diff):
        if path.endswith("__init__.py") or _is_test_path(path):
            continue
        base = os.path.splitext(os.path.basename(path))[0]
        if _is_file_unused(base, repo_root):
            findings.append(f"Possibly unused file: {path}")
    _append_with_severity(findings, errors, warnings, config.unused_file_severity)


def _is_test_path(path: str) -> bool:
    """Return True if the path refers to a test file."""
    parts = Path(path).parts
    if "tests" in parts:
        return True
    return Path(path).name.startswith("test_")


def _module_function_names(tree: ast.AST) -> list[str]:
    """Return module-level function names."""
    names: list[str] = []
    for node in getattr(tree, "body", []):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            names.append(node.name)
    return names


def _read_text_file(path: str) -> str | None:
    """Read file contents from an absolute path."""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def _iter_python_files(repo_root: str) -> Iterator[str]:
    """Yield Python file paths under the repo root."""
    for root, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _IGNORE_DIRS]
        for fname in files:
            if fname.endswith(".py"):
                yield os.path.join(root, fname)


def _is_unused_symbol(name: str, repo_root: str) -> bool:
    """Heuristic: symbol unused if its name occurs only once across repo files."""
    count = 0
    for fpath in _iter_python_files(repo_root):
        text = _read_text_file(fpath)
        if text is None:
            continue
        count += text.count(name)
        if count > 1:
            return False
    return True


def _is_file_unused(stem: str, repo_root: str) -> bool:
    """Heuristic: file unused if its stem occurs only once across repo files."""
    count = 0
    for fpath in _iter_python_files(repo_root):
        text = _read_text_file(fpath)
        if text is None:
            continue
        count += text.count(stem)
        if count > 1:
            return False
    return True


_IGNORE_DIRS = {".git", ".venv", ".governor", "__pycache__", ".pytest_cache", ".ruff_cache"}


def _list_tracked_files(repo_root: str) -> list[str]:
    """List tracked files in the repo using git, with a filesystem fallback."""
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode == 0:
        return sorted([line.strip() for line in proc.stdout.splitlines() if line.strip()])
    files: list[str] = []
    for root, dirs, filenames in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _IGNORE_DIRS]
        for fname in filenames:
            full = os.path.join(root, fname)
            files.append(os.path.relpath(full, repo_root))
    return sorted(files)


def _hash_file(path: str) -> str:
    """Compute a SHA-256 hash for a file."""
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _file_hashes(files: list[str], repo_root: str) -> dict[str, str]:
    """Compute content hashes for a set of files."""
    hashes: dict[str, str] = {}
    for rel in sorted(set(files)):
        full = os.path.join(repo_root, rel)
        if not os.path.isfile(full):
            continue
        try:
            hashes[rel] = _hash_file(full)
        except FileNotFoundError:
            continue
    return hashes


def _append_duplicate_files(
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Detect duplicate file contents in changed files."""
    if not config.detect_duplicate_files or not diff.changed_files:
        return
    tracked = _list_tracked_files(repo_root)
    hashes = _file_hashes(tracked, repo_root)
    by_hash: dict[str, list[str]] = {}
    for path, digest in hashes.items():
        by_hash.setdefault(digest, []).append(path)
    for digest in by_hash:
        by_hash[digest].sort()
    findings: list[str] = []
    for path in sorted(set(diff.changed_files)):
        digest = hashes.get(path)
        if not digest:
            continue
        dupes = [p for p in by_hash.get(digest, []) if p != path]
        if dupes:
            findings.append(f"Duplicate file content: {path} matches {dupes[0]}")
    _append_with_severity(findings, errors, warnings, config.duplicate_file_severity)


def _function_fingerprint(node: ast.AST) -> str:
    """Create a normalized fingerprint for a function body."""
    cls = ast.AsyncFunctionDef if isinstance(node, ast.AsyncFunctionDef) else ast.FunctionDef
    kwargs = {
        "name": "<fn>",
        "args": node.args,
        "body": node.body,
        "decorator_list": node.decorator_list,
        "returns": node.returns,
        "type_comment": getattr(node, "type_comment", None),
    }
    if hasattr(node, "type_params"):
        kwargs["type_params"] = node.type_params
    normalized = cls(**kwargs)
    return ast.dump(normalized, include_attributes=False)


def _collect_functions(files: list[str], repo_root: str) -> list[tuple[str, str, str, int]]:
    """Collect function fingerprints and locations from Python files."""
    functions: list[tuple[str, str, str, int]] = []
    for path in sorted(set(files)):
        if not path.endswith(".py"):
            continue
        full = os.path.join(repo_root, path)
        try:
            with open(full, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source, filename=path)
        except (FileNotFoundError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                functions.append(
                    (
                        _function_fingerprint(node),
                        path,
                        node.name,
                        int(getattr(node, "lineno", 0)),
                    )
                )
    return functions


def _append_duplicate_functions(
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Detect duplicate function bodies for changed Python files."""
    if not config.detect_duplicate_functions or not diff.changed_files:
        return
    tracked = _list_tracked_files(repo_root)
    all_funcs = _collect_functions(tracked, repo_root)
    by_fingerprint: dict[str, list[tuple[str, str, int]]] = {}
    for fingerprint, path, name, lineno in all_funcs:
        by_fingerprint.setdefault(fingerprint, []).append((path, name, lineno))
    for fingerprint in by_fingerprint:
        by_fingerprint[fingerprint].sort()

    changed = {p for p in diff.changed_files if p.endswith(".py")}
    findings: list[str] = []
    for fingerprint, path, name, lineno in all_funcs:
        if path not in changed:
            continue
        candidates = [
            item for item in by_fingerprint.get(fingerprint, []) if item != (path, name, lineno)
        ]
        if candidates:
            other_path, other_name, _other_lineno = candidates[0]
            findings.append(
                f"Duplicate function body: {path}::{name} matches {other_path}::{other_name}"
            )
    _append_with_severity(findings, errors, warnings, config.duplicate_function_severity)


def _directory_hashes(file_hashes: dict[str, str]) -> dict[str, str]:
    """Compute directory hashes based on file hashes."""
    dir_entries: dict[str, list[tuple[str, str]]] = {}
    for file_path, digest in file_hashes.items():
        parts = Path(file_path).parts
        for i in range(1, len(parts)):
            dir_path = os.path.join(*parts[:i])
            rel_path = os.path.join(*parts[i:])
            dir_entries.setdefault(dir_path, []).append((rel_path, digest))
    dir_hashes: dict[str, str] = {}
    for dir_path, entries in dir_entries.items():
        hasher = hashlib.sha256()
        for rel_path, digest in sorted(entries):
            hasher.update(rel_path.encode("utf-8"))
            hasher.update(b"\0")
            hasher.update(digest.encode("utf-8"))
            hasher.update(b"\n")
        dir_hashes[dir_path] = hasher.hexdigest()
    return dir_hashes


def _changed_dirs(paths: list[str]) -> set[str]:
    """Return the set of directories containing changed files."""
    dirs: set[str] = set()
    for path in paths:
        parts = Path(path).parts
        for i in range(1, len(parts)):
            dirs.add(os.path.join(*parts[:i]))
    return dirs


def _append_duplicate_folders(
    diff: DiffResult,
    config: Config,
    repo_root: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    """Detect duplicate folder contents for changed directories."""
    if not config.detect_duplicate_folders or not diff.changed_files:
        return
    tracked = _list_tracked_files(repo_root)
    file_hashes = _file_hashes(tracked, repo_root)
    dir_hashes = _directory_hashes(file_hashes)
    findings: list[str] = []
    for dir_path in sorted(_changed_dirs(diff.changed_files)):
        digest = dir_hashes.get(dir_path)
        if not digest:
            continue
        dupes = [p for p, h in dir_hashes.items() if h == digest and p != dir_path]
        if dupes:
            dupes.sort()
            findings.append(f"Duplicate folder content: {dir_path} matches {dupes[0]}")
    _append_with_severity(findings, errors, warnings, config.duplicate_folder_severity)
