"""Module YAML schema management for Governor v2."""

from __future__ import annotations

from pathlib import Path

from governor.v2.fs import atomic_write_text

MODULE_YAML_SCHEMA_TEXT = """# Governor v2 module YAML schema (JSON Schema in YAML form)
$schema: "https://json-schema.org/draft/2020-12/schema"
$id: "https://governor.local/schema/module-v1"
title: "Governor Module Schema"
type: object
required:
  - schema_version
  - module_name
  - gates
  - diagnostics
  - diagnostics_profiles
properties:
  schema_version:
    type: integer
    const: 1
  module_name:
    type: string
    minLength: 1
  gates:
    type: array
    items:
      type: object
      required:
        - id
        - kind
        - command
        - structured_output
      properties:
        id:
          type: string
          minLength: 1
        kind:
          type: string
          enum: [shell, python]
        runner:
          type: [string, "null"]
        command:
          type: array
          items:
            type: string
        structured_output:
          type: object
        pass_when:
          type: object
      additionalProperties: true
  diagnostics:
    type: array
    items:
      type: object
      required:
        - id
        - collector
        - mode
      properties:
        id:
          type: string
          minLength: 1
        collector:
          type: string
          minLength: 1
        mode:
          type: string
        profiles:
          type: array
          items:
            type: string
      additionalProperties: true
  diagnostics_profiles:
    type: object
    additionalProperties:
      type: object
additionalProperties: true
"""


def schema_path_for_module(module_path: Path) -> Path:
    """Return deterministic schema path for a module yaml path."""
    return module_path.with_suffix(".schema.yaml")


def ensure_module_yaml_schema(schema_path: Path) -> None:
    """Ensure module schema file exists and is refreshed to current content."""
    content = MODULE_YAML_SCHEMA_TEXT
    try:
        existing = schema_path.read_text(encoding="utf-8")
    except OSError:
        existing = None
    if existing == content:
        return
    atomic_write_text(schema_path, content)
