# Variables and Interpolation

The Governor supports a small, safe placeholder renderer to reuse outputs across tasks.

## Output Store
- Location: `.governor/outputs.json` (not committed; uploaded as CI artifact).
- Schema: `{ "schema_version": 1, "outputs": {"<task_id>": {"<key>": <value>, ...}}, "run_id": "<timestamp>" }`.
- Each Governor run can append or update entries for the task it executes.

## Template Syntax
- Canonical form: `{{ outputs["TASK-ID"].key }}`
- Dot access is allowed for nested dict keys that are valid identifiers: `{{ outputs.TASK_001.key }}`.
- Filters (applied left-to-right): `default(value)`, `lower`, `upper`, `replace(old, new)`, `tojson`.
- Undefined variables cause a hard failure unless `default` is applied.
- Forbidden constructs: loops, conditionals, macros, function calls, `{% ... %}`, `{# ... #}`.

## Examples
- Basic reuse: `database: {{ outputs["TASK-001"].db_url }}`
- Defaulting: `user: {{ outputs["TASK-002"].username | default("guest") }}`
- Transform: `slug: {{ outputs["TASK-003"].name | lower | replace(" ", "-") }}`

## Recording
- Every render operation is recorded in the evidence bundle with the template string and the variables referenced.

Use templates in task descriptions, configs, or any Governor-managed file that needs deterministic substitution.
