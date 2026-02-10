from __future__ import annotations

import ast
import hashlib
import os
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from .diff import DiffResult
from .utils import changed_python_files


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


def diff_budget_issues(diff: DiffResult, budgets: dict[str, Any]) -> list[str]:
    """Evaluate diff budget policies against the diff."""
    issues: list[str] = []
    max_files = budgets.get("max_files_changed")
    max_lines = budgets.get("max_lines_changed")
    max_added = budgets.get("max_lines_added")
    max_removed = budgets.get("max_lines_removed")

    if max_files is not None:
        if len(diff.changed_files) > int(max_files):
            issues.append(f"Too many files changed: {len(diff.changed_files)} > {int(max_files)}")
    if max_lines is not None:
        if diff.total_lines > int(max_lines):
            issues.append(f"Too many lines changed: {diff.total_lines} > {int(max_lines)}")
    if max_added is not None:
        if diff.total_added > int(max_added):
            issues.append(f"Too many lines added: {diff.total_added} > {int(max_added)}")
    if max_removed is not None:
        if diff.total_removed > int(max_removed):
            issues.append(f"Too many lines removed: {diff.total_removed} > {int(max_removed)}")
    return issues


def docstring_issues(diff: DiffResult, repo_root: str, docs_policy: dict[str, Any]) -> list[str]:
    """Return missing docstring issues for changed Python files."""
    if not docs_policy.get("docstring_required"):
        return []
    issues: list[str] = []
    for path in changed_python_files(diff):
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        issues.extend(_docstring_issues_for_tree(tree, path))
    return issues


def _docstring_issues_for_tree(tree: ast.AST, path: str) -> list[str]:
    """Collect missing docstrings for a parsed tree."""
    issues: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            if ast.get_docstring(node, clean=False):
                continue
            issues.append(f"Missing docstring: {path}::{node.name}")
    return issues


def comment_ratio_issues(
    diff: DiffResult, repo_root: str, docs_policy: dict[str, Any]
) -> list[str]:
    """Return low comment ratio issues when configured."""
    min_ratio = docs_policy.get("min_comment_ratio")
    if min_ratio is None:
        return []
    try:
        min_ratio = float(min_ratio)
    except (TypeError, ValueError):
        return ["Invalid docs_policy.min_comment_ratio"]
    issues: list[str] = []
    if min_ratio > 0:
        for path in changed_python_files(diff):
            source = _read_text(repo_root, path)
            if source is None:
                continue
            ratio = _comment_ratio(source)
            if ratio is None:
                continue
            if ratio < min_ratio:
                issues.append(f"Low comment ratio ({ratio:.2f} < {min_ratio}): {path}")
    return issues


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


def _node_length(node: ast.FunctionDef | ast.AsyncFunctionDef) -> int | None:
    """Return the function length in lines when available."""
    end_line = getattr(node, "end_lineno", None)
    if end_line is None:
        return None
    return end_line - node.lineno + 1


def simplicity_issues(diff: DiffResult, repo_root: str, simplicity: dict[str, Any]) -> list[str]:
    """Collect simplicity issues for changed Python files."""
    issues: list[str] = []
    limits = {
        "max_function_lines": simplicity.get("max_function_lines"),
        "max_branches": simplicity.get("max_branches"),
        "max_nesting": simplicity.get("max_nesting"),
        "max_params": simplicity.get("max_params"),
        "max_returns": simplicity.get("max_returns"),
        "max_bool_ops": simplicity.get("max_bool_ops"),
    }
    for path in changed_python_files(diff):
        tree = _load_tree(repo_root, path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                continue
            issues.extend(_simplicity_issues_for_node(node, limits, path))
    return issues


def _simplicity_issues_for_node(
    node: ast.FunctionDef | ast.AsyncFunctionDef,
    limits: dict[str, Any],
    path: str,
) -> list[str]:
    """Collect simplicity findings for a single function node."""
    issues: list[str] = []
    location = f"{path}::{node.name}"
    length = _node_length(node)
    max_len = limits.get("max_function_lines")
    if length is not None and max_len is not None:
        if length > int(max_len):
            issues.append("Simplicity max_function_lines " f"({length} > {max_len}): {location}")
    params = _count_params(node)
    max_params = limits.get("max_params")
    if max_params is not None and params > int(max_params):
        issues.append(f"Simplicity max_params ({params} > {max_params}): {location}")
    metrics = _FunctionMetrics(node)
    metrics.visit(node)
    issues.extend(_metric_issues(metrics, limits, location))
    return issues


def _metric_issues(metrics: _FunctionMetrics, limits: dict[str, Any], location: str) -> list[str]:
    """Collect simplicity findings based on computed metrics."""
    issues: list[str] = []
    branch_issue = _limit_issue(
        limits.get("max_branches"),
        metrics.branch_count,
        "max_branches",
        location,
    )
    if branch_issue:
        issues.append(branch_issue)

    nesting_issue = _limit_issue(
        limits.get("max_nesting"),
        metrics.max_nesting,
        "max_nesting",
        location,
    )
    if nesting_issue:
        issues.append(nesting_issue)

    return_issue = _limit_issue(
        limits.get("max_returns"),
        metrics.return_count,
        "max_returns",
        location,
    )
    if return_issue:
        issues.append(return_issue)

    bool_issue = _limit_issue(
        limits.get("max_bool_ops"),
        metrics.bool_ops,
        "max_bool_ops",
        location,
    )
    if bool_issue:
        issues.append(bool_issue)
    return issues


def _limit_issue(limit: Any, actual: int, label: str, location: str) -> str | None:
    """Return a limit issue string when a limit is exceeded."""
    if limit is None:
        return None
    if actual > int(limit):
        return f"Simplicity {label} ({actual} > {limit}): {location}"
    return None


def _is_test_path(path: str) -> bool:
    """Return True if the path refers to a test file."""
    parts = Path(path).parts
    if "tests" in parts:
        return True
    return Path(path).name.startswith("test_")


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


def analysis_issues(diff: DiffResult, repo_root: str, analysis: dict[str, Any]) -> list[str]:
    """Evaluate analysis heuristics for changed files."""
    issues: list[str] = []
    if analysis.get("detect_unused_functions"):
        issues.extend(_unused_function_issues(diff, repo_root))
    if analysis.get("detect_unused_files"):
        issues.extend(_unused_file_issues(diff, repo_root))
    if analysis.get("detect_duplicate_files"):
        issues.extend(_duplicate_file_issues(diff, repo_root))
    if analysis.get("detect_duplicate_functions"):
        issues.extend(_duplicate_function_issues(diff, repo_root))
    if analysis.get("detect_duplicate_folders"):
        issues.extend(_duplicate_folder_issues(diff, repo_root))
    return issues


def _unused_function_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect unused functions in changed files."""
    issues: list[str] = []
    for path in changed_python_files(diff):
        if _is_test_path(path):
            continue
        issues.extend(_unused_function_issues_for_path(path, repo_root))
    return issues


def _unused_function_issues_for_path(path: str, repo_root: str) -> list[str]:
    """Detect unused functions in a single file."""
    tree = _load_tree(repo_root, path)
    if tree is None:
        return []
    functions = [
        node for node in tree.body if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
    ]
    issues: list[str] = []
    for node in functions:
        if _is_unused_symbol(node.name, repo_root):
            issues.append(f"Unused function: {path}::{node.name}")
    return issues


def _unused_file_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect unused files in changed files."""
    issues: list[str] = []
    for path in changed_python_files(diff):
        if path.endswith("__init__.py") or _is_test_path(path):
            continue
        full_path = os.path.join(repo_root, path)
        if not os.path.exists(full_path):
            continue
        base = os.path.splitext(os.path.basename(path))[0]
        if _is_file_unused(base, repo_root):
            issues.append(f"Possibly unused file: {path}")
    return issues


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


def _duplicate_file_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect duplicate file contents in changed files."""
    if not diff.changed_files:
        return []
    tracked = _list_tracked_files(repo_root)
    hashes = _file_hashes(tracked, repo_root)
    by_hash: dict[str, list[str]] = {}
    for path, digest in hashes.items():
        by_hash.setdefault(digest, []).append(path)
    for digest in by_hash:
        by_hash[digest].sort()
    issues: list[str] = []
    for path in sorted(set(diff.changed_files)):
        digest = hashes.get(path)
        if not digest:
            continue
        dupes = [p for p in by_hash.get(digest, []) if p != path]
        if dupes:
            issues.append(f"Duplicate file content: {path} matches {dupes[0]}")
    return issues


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


def _duplicate_function_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect duplicate function bodies for changed Python files."""
    if not diff.changed_files:
        return []
    tracked = _list_tracked_files(repo_root)
    all_funcs = _collect_functions(tracked, repo_root)
    by_fingerprint: dict[str, list[tuple[str, str, int]]] = {}
    for fingerprint, path, name, lineno in all_funcs:
        by_fingerprint.setdefault(fingerprint, []).append((path, name, lineno))
    for fingerprint in by_fingerprint:
        by_fingerprint[fingerprint].sort()

    changed = {p for p in diff.changed_files if p.endswith(".py")}
    issues: list[str] = []
    for fingerprint, path, name, lineno in all_funcs:
        if path not in changed:
            continue
        candidates = [
            item for item in by_fingerprint.get(fingerprint, []) if item != (path, name, lineno)
        ]
        if candidates:
            other_path, other_name, _other_lineno = candidates[0]
            issues.append(
                f"Duplicate function body: {path}::{name} matches {other_path}::{other_name}"
            )
    return issues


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


def _duplicate_folder_issues(diff: DiffResult, repo_root: str) -> list[str]:
    """Detect duplicate folder contents for changed directories."""
    if not diff.changed_files:
        return []
    tracked = _list_tracked_files(repo_root)
    file_hashes = _file_hashes(tracked, repo_root)
    dir_hashes = _directory_hashes(file_hashes)
    issues: list[str] = []
    for dir_path in sorted(_changed_dirs(diff.changed_files)):
        digest = dir_hashes.get(dir_path)
        if not digest:
            continue
        dupes = [p for p, h in dir_hashes.items() if h == digest and p != dir_path]
        if dupes:
            dupes.sort()
            issues.append(f"Duplicate folder content: {dir_path} matches {dupes[0]}")
    return issues


def evaluate_policies(
    diff: DiffResult, repo_root: str, policies: dict[str, Any]
) -> tuple[bool, list[str], list[str]]:
    """Evaluate policies and return pass flag, errors, warnings."""
    errors: list[str] = []
    warnings: list[str] = []

    errors.extend(diff_budget_issues(diff, policies.get("diff_budgets", {})))
    errors.extend(docstring_issues(diff, repo_root, policies.get("docs_policy", {})))
    errors.extend(comment_ratio_issues(diff, repo_root, policies.get("docs_policy", {})))
    errors.extend(analysis_issues(diff, repo_root, policies.get("analysis", {})))

    simplicity = policies.get("simplicity", {})
    simplicity_issues_list = simplicity_issues(diff, repo_root, simplicity)
    severity = str(simplicity.get("severity", "fail"))
    if simplicity_issues_list:
        if severity == "warn":
            warnings.extend(simplicity_issues_list)
        else:
            errors.extend(simplicity_issues_list)

    return not errors, errors, warnings
