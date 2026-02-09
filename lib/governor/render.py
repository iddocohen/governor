from __future__ import annotations

import ast
import dataclasses
import json
import re
from typing import Any


class TemplateError(RuntimeError):
    pass


@dataclasses.dataclass
class RenderEvent:
    template: str
    variables: list[str]


PLACEHOLDER = re.compile(r"{{\s*(.*?)\s*}}")
DEFAULT_FORBIDDEN = ["{%", "%}", "{#", "#}"]
DEFAULT_FILTERS = {"default", "lower", "upper", "replace", "tojson"}


def validate_template_policy(policy: dict[str, Any]) -> tuple[bool, str]:
    """Validate template safety policy inputs."""
    forbid_tokens = list(policy.get("forbid_tokens") or [])
    allow_filters = set(policy.get("allow_filters") or [])
    undefined_vars = policy.get("undefined_vars")

    if forbid_tokens != DEFAULT_FORBIDDEN:
        return False, "template_safety.forbid_tokens does not match required defaults"
    if allow_filters != DEFAULT_FILTERS:
        return False, "template_safety.allow_filters does not match required defaults"
    if undefined_vars != "error":
        return False, "template_safety.undefined_vars must be 'error'"
    return True, ""


def _validate_template(template: str, policy: dict[str, Any] | None = None) -> None:
    forbid_tokens = DEFAULT_FORBIDDEN
    if policy and policy.get("forbid_tokens"):
        forbid_tokens = list(policy.get("forbid_tokens") or [])
    for token in forbid_tokens:
        if token in template:
            raise TemplateError("Block tags are not supported")


def _extract_path(expr: str) -> tuple[list[str], str]:
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise TemplateError(f"Invalid expression: {expr}") from exc

    def walk(n: ast.AST) -> list[str]:
        if isinstance(n, ast.Name):
            if n.id != "outputs":
                raise TemplateError("Only 'outputs' root is allowed")
            return []
        if isinstance(n, ast.Attribute):
            return walk(n.value) + [n.attr]
        if isinstance(n, ast.Subscript):
            if isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                key = n.slice.value
            elif isinstance(n.slice, ast.Str):  # pragma: no cover - Py<3.8 compatibility
                key = n.slice.s
            else:
                raise TemplateError("Subscript must be a string literal")
            return walk(n.value) + [key]
        raise TemplateError("Unsupported expression element")

    path = walk(node)
    if not path:
        raise TemplateError("Expression must reference a key within outputs")
    return path, expr.strip()


def _apply_filters(
    value: Any,
    filters: list[tuple[str, list[Any]]],
    missing: bool,
    policy: dict[str, Any] | None = None,
) -> tuple[Any, bool]:
    allowed = DEFAULT_FILTERS
    if policy and policy.get("allow_filters"):
        allowed = set(policy.get("allow_filters") or [])
    for name, args in filters:
        if name not in allowed:
            raise TemplateError(f"Unsupported filter: {name}")
        if name == "default":
            if not args:
                raise TemplateError("default filter requires a value")
            if missing:
                value = args[0]
                missing = False
            continue
        if missing:
            raise TemplateError("Undefined variable and no default provided")
        if name == "lower":
            value = str(value).lower()
        elif name == "upper":
            value = str(value).upper()
        elif name == "replace":
            if len(args) != 2:
                raise TemplateError("replace filter needs old and new values")
            value = str(value).replace(str(args[0]), str(args[1]))
        elif name == "tojson":
            value = json.dumps(value, ensure_ascii=False)
    return value, missing


def _parse_filters(parts: list[str]) -> list[tuple[str, list[Any]]]:
    filters: list[tuple[str, list[Any]]] = []
    for segment in parts:
        if not segment:
            continue
        if "(" in segment:
            name, _, arg_str = segment.partition("(")
            arg_str = arg_str.rstrip(")")
            args = []
            if arg_str.strip():
                try:
                    parsed = ast.literal_eval(f"({arg_str},)")
                    args = list(parsed)
                except Exception as exc:  # pragma: no cover - defensive
                    raise TemplateError(f"Invalid filter arguments for {name}") from exc
        else:
            name = segment
            args = []
        filters.append((name.strip(), args))
    return filters


def _resolve(context: dict[str, Any], path: list[str]) -> tuple[Any, bool]:
    value: Any = context.get("outputs", {})
    missing = False
    for key in path:
        if isinstance(value, dict) and key in value:
            value = value[key]
        else:
            missing = True
            value = None
            break
    return value, missing


def render_template(
    template: str, context: dict[str, Any], policy: dict[str, Any] | None = None
) -> tuple[str, RenderEvent]:
    _validate_template(template, policy)
    variables: list[str] = []

    def replacer(match: re.Match[str]) -> str:
        expression = match.group(1)
        parts = [p.strip() for p in expression.split("|")]
        var_expr = parts[0]
        path, original = _extract_path(var_expr)
        variables.append(original)
        filters = _parse_filters(parts[1:]) if len(parts) > 1 else []
        value, missing = _resolve(context, path)
        value, missing = _apply_filters(value, filters, missing, policy)
        if missing:
            raise TemplateError("Undefined variable")
        return str(value)

    rendered = PLACEHOLDER.sub(replacer, template)
    event = RenderEvent(template=template, variables=variables)
    return rendered, event
