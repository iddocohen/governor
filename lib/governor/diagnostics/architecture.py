"""Diagnostics for import-layer architecture contracts."""

from __future__ import annotations

import ast
import fnmatch
import os
from typing import Any

import yaml

from governor.diagnostics.model import Diagnostic, DiagnosticLocation, severity_from_setting


def _load_contract_file(repo_root: str, contract_file: str) -> list[dict[str, Any]]:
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
    imports = [
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    ]
    imports.extend(
        node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.module
    )
    return imports


def _normalized_rules(rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for rule in rules:
        sources = [str(p) for p in rule.get("sources") or []]
        forbids = [str(p) for p in rule.get("forbid_imports") or []]
        if not sources or not forbids:
            continue
        normalized.append(
            {
                "id": str(rule.get("id", "")),
                "sources": sources,
                "forbid_imports": forbids,
            }
        )
    return normalized


def _load_rules(
    repo_root: str, contract_config: dict[str, Any]
) -> tuple[list[dict[str, Any]], str]:
    inline_rules = contract_config.get("rules")
    if isinstance(inline_rules, list):
        return _normalized_rules(inline_rules), "governor.intent.yaml"
    contract_file = str(contract_config.get("contract_file", ""))
    if not contract_file:
        return [], "governor.intent.yaml"
    return _normalized_rules(_load_contract_file(repo_root, contract_file)), contract_file


def _violations(imports: list[str], forbids: list[str]) -> list[str]:
    return [
        imp
        for imp in imports
        if any(imp == forbidden or imp.startswith(f"{forbidden}.") for forbidden in forbids)
    ]


def _rule_diagnostics(
    path: str,
    imports: list[str],
    rule: dict[str, Any],
    severity: str,
    contract_file: str,
) -> list[Diagnostic]:
    if not _matches(path, rule["sources"]):
        return []
    violations = _violations(imports, rule["forbid_imports"])
    return [
        Diagnostic(
            code="GOV_ARCH_IMPORT",
            severity=severity,
            category="architecture",
            message=(
                "Import '{imp}' violates architecture rule {rule_id}".format(
                    imp=imp,
                    rule_id=rule["id"],
                )
            ),
            fix="Remove or refactor the dependency to respect layer contracts.",
            location=DiagnosticLocation(path=path, line=1, column=1),
            evidence=[contract_file],
        )
        for imp in violations
    ]


def collect_architecture_diagnostics(
    snapshot: dict[str, str],
    repo_root: str,
    contract_config: dict[str, Any],
) -> list[Diagnostic]:
    """Collect architecture import contract diagnostics."""
    severity = severity_from_setting(contract_config.get("severity", "warn"))
    rules, evidence_source = _load_rules(repo_root, contract_config)
    diagnostics: list[Diagnostic] = []
    if not rules or severity is None:
        return diagnostics

    for path in sorted(snapshot):
        content = snapshot[path]
        try:
            tree = ast.parse(content, filename=path)
        except SyntaxError:
            continue
        imports = _imports_from_tree(tree)
        for rule in rules:
            diagnostics.extend(
                _rule_diagnostics(path, imports, rule, severity, evidence_source)
            )
    return diagnostics
