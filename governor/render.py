from __future__ import annotations

import ast
import dataclasses
import json
import re
from typing import Any, Dict, List, Tuple


class TemplateError(RuntimeError):
    pass


@dataclasses.dataclass
class RenderEvent:
    template: str
    variables: List[str]


PLACEHOLDER = re.compile(r"{{\s*(.*?)\s*}}")


def _validate_template(template: str) -> None:
    if "{%" in template or "{#" in template:
        raise TemplateError("Block tags are not supported")


def _extract_path(expr: str) -> Tuple[List[str], str]:
    try:
        node = ast.parse(expr, mode="eval").body
    except SyntaxError as exc:
        raise TemplateError(f"Invalid expression: {expr}") from exc

    def walk(n: ast.AST) -> List[str]:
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


def _apply_filters(value: Any, filters: List[Tuple[str, List[Any]]], missing: bool) -> Tuple[Any, bool]:
    for name, args in filters:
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
        else:
            raise TemplateError(f"Unsupported filter: {name}")
    return value, missing


def _parse_filters(parts: List[str]) -> List[Tuple[str, List[Any]]]:
    filters: List[Tuple[str, List[Any]]] = []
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


def _resolve(context: Dict[str, Any], path: List[str]) -> Tuple[Any, bool]:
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


def render_template(template: str, context: Dict[str, Any]) -> Tuple[str, RenderEvent]:
    _validate_template(template)
    variables: List[str] = []

    def replacer(match: re.Match[str]) -> str:
        expression = match.group(1)
        parts = [p.strip() for p in expression.split("|")]
        var_expr = parts[0]
        path, original = _extract_path(var_expr)
        variables.append(original)
        filters = _parse_filters(parts[1:]) if len(parts) > 1 else []
        value, missing = _resolve(context, path)
        value, missing = _apply_filters(value, filters, missing)
        if missing:
            raise TemplateError("Undefined variable")
        return str(value)

    rendered = PLACEHOLDER.sub(replacer, template)
    event = RenderEvent(template=template, variables=variables)
    return rendered, event
