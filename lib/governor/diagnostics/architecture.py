from __future__ import annotations

import ast
import fnmatch
import os
from typing import Any

import yaml

from governor.diagnostics.model import Diagnostic, DiagnosticLocation


def _load_contracts(repo_root: str, contract_file: str) -> list[dict[str, Any]]:
    if not contract_file:
        return []
    path = os.path.join(repo_root, contract_file)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}
    rules = data.get("rules") or []
    if not isinstance(rules, list):
        return []
    return [rule for rule in rules if isinstance(rule, dict)]


def _matches(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def _imports_from_tree(tree: ast.AST) -> list[str]:
    imports: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imports.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.module:
                imports.append(node.module)
    return imports


def collect_architecture_diagnostics(
    snapshot: dict[str, str],
    repo_root: str,
    contract_config: dict[str, Any],
) -> list[Diagnostic]:
    """Collect architecture import contract diagnostics."""
    contract_file = str(contract_config.get("contract_file", ""))
    severity = str(contract_config.get("severity", "warn"))
    rules = _load_contracts(repo_root, contract_file)
    diagnostics: list[Diagnostic] = []
    if not rules:
        return diagnostics

    for path in sorted(snapshot):
        content = snapshot[path]
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        imports = _imports_from_tree(tree)
        for rule in rules:
            sources = [str(p) for p in rule.get("sources") or []]
            forbid_imports = [str(p) for p in rule.get("forbid_imports") or []]
            if not sources or not forbid_imports:
                continue
            if not _matches(path, sources):
                continue
            for imp in imports:
                if any(
                    imp == forbidden or imp.startswith(f"{forbidden}.")
                    for forbidden in forbid_imports
                ):
                    diagnostics.append(
                        Diagnostic(
                            code="GOV_ARCH_IMPORT",
                            severity=severity,
                            category="architecture",
                            message=(
                                "Import '{imp}' violates architecture rule {rule_id}".format(
                                    imp=imp,
                                    rule_id=rule.get("id", ""),
                                )
                            ),
                            fix="Remove or refactor the dependency to respect layer contracts.",
                            location=DiagnosticLocation(path=path, line=1, column=1),
                            evidence=[contract_file],
                        )
                    )
    return diagnostics
