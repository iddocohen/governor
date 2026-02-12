"""Tests for v2 expression evaluator."""

from __future__ import annotations

import pytest

from governor.v2.evaluator import EvalError, compare, evaluate_expression, select

DOC = {
    "tests": {"failures": 0, "errors": 1, "items": [1, 2, 3]},
    "metrics": {"coverage": 82.5},
}


def test_selector_extraction_with_jsonpath_style() -> None:
    """Selectors should support JSONPath-like and native JMESPath forms."""
    assert select(DOC, "$.tests.failures") == 0
    assert select(DOC, "tests.items[1]") == 2


def test_comparison_operations() -> None:
    """Comparison operators should evaluate deterministically."""
    assert compare(DOC, "metrics.coverage", ">=", 80).ok
    assert compare(DOC, "tests.errors", "!=", 0).ok
    assert not compare(DOC, "tests.failures", ">", 0).ok


def test_boolean_expression_and_missing_behavior() -> None:
    """Missing-path mode should be deterministic for false/error behaviors."""
    expr = "tests.failures == `0` && tests.errors == `1`"
    assert evaluate_expression(DOC, expr).ok

    assert not evaluate_expression(DOC, "tests.missing", missing="false").ok
    with pytest.raises(EvalError):
        evaluate_expression(DOC, "tests.missing", missing="error")
