# Config and Module Configuration

Governor v2 now uses two configuration layers:

1. `.governor/config.json`: runtime policy and command behavior.
2. `modules/<name>.yaml`: module-specific gates, diagnostics wiring, and diagnostics profile settings.

## `.governor/config.json`

`schema_version: 3`

```json
{
  "schema_version": 3,
  "include_globs": ["**/*.py", "**/*.md", "**/*.yaml", "**/*.yml", "**/*.toml"],
  "exclude_globs": [".git/**", ".governor/**", ".venv/**", "__pycache__/**"],
  "max_files_changed": 200,
  "max_lines_added": 5000,
  "max_lines_deleted": 5000,
  "path_allowed": [],
  "path_forbidden": [],
  "module_name": "python",
  "module_path": "modules/python.yaml",
  "gate_order": ["budgets", "ruff", "pyright", "pytest", "coverage"],
  "diagnostics_profile": "default",
  "fatal_categories": [],
  "fatal_codes": [],
  "top_n_per_category": 10
}
```

Field notes:
- `include_globs` / `exclude_globs`: deterministic target filtering.
- budget fields: enforced by the `budgets` gate.
- `path_allowed` / `path_forbidden`: path-level policy checks.
- `module_name` / `module_path`: selected module.
- `gate_order`: runtime execution order for module gates.
- `diagnostics_profile`: active profile name (`minimal|default|strict`).
- `fatal_categories` / `fatal_codes`: explicit fail triggers for diagnostics.
- `top_n_per_category`: display truncation limit.

## `modules/python.yaml`

Module YAML defines:
- gate definitions (`gates`)
- diagnostics pipeline entries (`diagnostics`)
- module-scoped profile settings (`diagnostics_profiles`)

See `docs/modules.md` for full schema and examples.

## Effective Value Resolution

For `governor run` effective values:
1. `.governor/config.json` provides runtime policy fields.
2. `modules/python.yaml` provides diagnostics profile content and module gate/diagnostic definitions.

Use `governor config` to inspect the resolved table with source attribution.

## Legacy Intent Migration

If a legacy `governor.intent.yaml` is present, `governor init` migrates relevant policy fields into `.governor/config.json`.
The runtime engine does not require `governor.intent.yaml` anymore.
