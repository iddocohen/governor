"""Deterministic JMESPath-based expression evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import jmespath


class EvalError(RuntimeError):
    """Raised when expression evaluation fails."""


@dataclass(frozen=True)
class EvalResult:
    """Structured evaluator result."""

    ok: bool
    value: Any


def _normalize_selector(selector: str) -> str:
    selector = selector.strip()
    if selector == "$":
        return "@"
    if selector.startswith("$."):
        return selector[2:]
    if selector.startswith("$"):
        return selector[1:]
    return selector


def select(document: Any, selector: str) -> Any:
    """Extract a value from a document using JMESPath/JSONPath-like syntax."""
    expression = _normalize_selector(selector)
    try:
        return jmespath.search(expression, document)
    except Exception as exc:  # pragma: no cover - defensive path
        raise EvalError(f"Invalid selector '{selector}': {exc}") from exc


def _to_bool(value: Any, missing: str) -> bool:
    if value is None:
        if missing == "error":
            raise EvalError("Expression resolved to missing/null value")
        return False
    return bool(value)


def evaluate_expression(document: Any, expression: str, missing: str = "false") -> EvalResult:
    """Evaluate a JMESPath expression and normalize to deterministic bool."""
    try:
        value = jmespath.search(expression, document)
    except Exception as exc:
        raise EvalError(f"Invalid expression '{expression}': {exc}") from exc
    return EvalResult(ok=_to_bool(value, missing), value=value)


def compare(
    document: Any,
    selector: str,
    op: str,
    expected: Any,
    *,
    missing: str = "false",
) -> EvalResult:
    """Evaluate a selector + comparison operation deterministically."""
    value = select(document, selector)
    if value is None and missing == "error":
        raise EvalError(f"Selector '{selector}' resolved to missing value")
    if value is None:
        return EvalResult(ok=False, value=value)
    if op == "==":
        ok = value == expected
    elif op == "!=":
        ok = value != expected
    elif op == "<":
        ok = value < expected
    elif op == "<=":
        ok = value <= expected
    elif op == ">":
        ok = value > expected
    elif op == ">=":
        ok = value >= expected
    else:
        raise EvalError(f"Unsupported comparison operator: {op}")
    return EvalResult(ok=ok, value=value)
