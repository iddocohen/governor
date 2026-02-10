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

    errors: list[str] = []
    if forbid_tokens != DEFAULT_FORBIDDEN:
        errors.append("template_safety.forbid_tokens does not match required defaults")
    if allow_filters != DEFAULT_FILTERS:
        errors.append("template_safety.allow_filters does not match required defaults")
    if undefined_vars != "error":
        errors.append("template_safety.undefined_vars must be 'error'")
    if errors:
        return False, "; ".join(errors)
    return True, ""


def _validate_template(template: str, policy: dict[str, Any] | None = None) -> None:
    """Validate template safety for block tags."""
    forbid_tokens = DEFAULT_FORBIDDEN
    if policy and policy.get("forbid_tokens"):
        forbid_tokens = list(policy.get("forbid_tokens") or [])
    for token in forbid_tokens:
        if token in template:
            raise TemplateError("Block tags are not supported")


def _extract_path(expr: str) -> tuple[list[str], str]:
    """Extract output lookup path from an expression."""
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise TemplateError(f"Invalid expression: {expr}") from exc

    path = _walk_output_path(node)
    if not path:
        raise TemplateError("Expression must reference a key within outputs")
    return path, expr.strip()


def _walk_output_path(node: ast.AST) -> list[str]:
    """Walk AST nodes and return the lookup path."""
    if isinstance(node, ast.Name):
        return _path_from_name(node)
    if isinstance(node, ast.Attribute):
        return _path_from_attribute(node)
    if isinstance(node, ast.Subscript):
        return _path_from_subscript(node)
    raise TemplateError("Unsupported expression element")


def _path_from_name(node: ast.Name) -> list[str]:
    if node.id != "outputs":
        raise TemplateError("Only 'outputs' root is allowed")
    return []


def _path_from_attribute(node: ast.Attribute) -> list[str]:
    return _walk_output_path(node.value) + [node.attr]


def _path_from_subscript(node: ast.Subscript) -> list[str]:
    key = _subscript_key(node.slice)
    return _walk_output_path(node.value) + [key]


def _subscript_key(slice_node: ast.AST) -> str:
    if isinstance(slice_node, ast.Constant) and isinstance(slice_node.value, str):
        return slice_node.value
    if isinstance(slice_node, ast.Str):  # pragma: no cover - Py<3.8 compatibility
        return slice_node.s
    raise TemplateError("Subscript must be a string literal")


def _apply_filters(
    value: Any,
    filters: list[tuple[str, list[Any]]],
    missing: bool,
    policy: dict[str, Any] | None = None,
) -> tuple[Any, bool]:
    """Apply allowed filters to a template value."""
    allowed = _allowed_filters(policy)
    for name, args in filters:
        if name not in allowed:
            raise TemplateError(f"Unsupported filter: {name}")
        if name == "default":
            value, missing = _apply_default(value, args, missing)
            continue
        if missing:
            raise TemplateError("Undefined variable and no default provided")
        value = _apply_named_filter(name, value, args)
    return value, missing


def _allowed_filters(policy: dict[str, Any] | None) -> set[str]:
    """Return allowed filters from policy or defaults."""
    if not policy:
        return DEFAULT_FILTERS
    allow_filters = policy.get("allow_filters")
    if allow_filters is None:
        return DEFAULT_FILTERS
    return set(allow_filters)


def _apply_default(value: Any, args: list[Any], missing: bool) -> tuple[Any, bool]:
    """Apply the default filter."""
    if not args:
        raise TemplateError("default filter requires a value")
    if missing:
        return args[0], False
    return value, missing


def _apply_named_filter(name: str, value: Any, args: list[Any]) -> Any:
    """Apply a named filter to a value."""
    handlers = {
        "lower": _filter_lower,
        "upper": _filter_upper,
        "replace": _filter_replace,
        "tojson": _filter_tojson,
    }
    handler = handlers.get(name)
    if handler is None:
        raise TemplateError(f"Unsupported filter: {name}")
    return handler(value, args)


def _filter_lower(value: Any, _args: list[Any]) -> Any:
    """Lowercase string conversion."""
    return str(value).lower()


def _filter_upper(value: Any, _args: list[Any]) -> Any:
    """Uppercase string conversion."""
    return str(value).upper()


def _filter_replace(value: Any, args: list[Any]) -> Any:
    """Replace substrings in a string value."""
    if len(args) != 2:
        raise TemplateError("replace filter needs old and new values")
    return str(value).replace(str(args[0]), str(args[1]))


def _filter_tojson(value: Any, _args: list[Any]) -> Any:
    """Convert value to JSON."""
    return json.dumps(value, ensure_ascii=False)


def _parse_filters(parts: list[str]) -> list[tuple[str, list[Any]]]:
    """Parse filter segments from a template expression."""
    filters: list[tuple[str, list[Any]]] = []
    for segment in parts:
        parsed = _parse_filter_segment(segment)
        if parsed is not None:
            filters.append(parsed)
    return filters


def _parse_filter_segment(segment: str) -> tuple[str, list[Any]] | None:
    """Parse a single filter segment."""
    if not segment:
        return None
    if "(" not in segment:
        return segment.strip(), []
    name, _, arg_str = segment.partition("(")
    args = _parse_filter_args(name, arg_str.rstrip(")"))
    return name.strip(), args


def _parse_filter_args(name: str, arg_str: str) -> list[Any]:
    """Parse filter arguments into a list."""
    if not arg_str.strip():
        return []
    try:
        parsed = ast.literal_eval(f"({arg_str},)")
    except Exception as exc:  # pragma: no cover - defensive
        raise TemplateError(f"Invalid filter arguments for {name}") from exc
    return list(parsed)


def _resolve(context: dict[str, Any], path: list[str]) -> tuple[Any, bool]:
    """Resolve a value from the outputs context."""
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
    """Render a template with the provided context."""
    _validate_template(template, policy)
    variables: list[str] = []

    def replacer(match: re.Match[str]) -> str:
        """Replace a placeholder match with rendered output."""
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
