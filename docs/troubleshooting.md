# Troubleshooting

## `Governor error: No such file or directory: 'ruff'`, `'pytest'`, or `'pyright'`

Install dev dependencies and run from activated venv:

```bash
pip install -r requirements-dev.txt
```

Governor falls back to `python -m ruff`, `python -m pytest`, and `python -m pyright` when
binaries are not on `PATH`.

## Structured Output Missing

If a gate expects structured output and the file/stdout payload is missing:
- verify `structured_output.source`
- verify `structured_output.path` for file-based formats
- verify the tool actually produced JSON/JUnit/SARIF

## Paths Are Unexpectedly Excluded

Check scope settings in `.governor/config.json`:
- `include_globs`
- `exclude_globs`

## Evaluator Errors

Typical causes:
- invalid JMESPath expression
- missing path with `missing: error`

Fix by validating expression against stored structured output (`gates/<gate_id>.json.gz`).

## Diagnostics Not Appearing

Check:
- selected profile (`minimal/default/strict`) in `.governor/config.json`
- module diagnostics entries and `profiles` lists
- module profile `new_only` behavior

## Inspecting a Run Directory

Given run id `20260211T134823Z_dc5a4c8`:

```bash
ls .governor/runs/2026/02/20260211T134823Z_dc5a4c8
```

Important files:
- `summary.json`: what `stats` and `compare` use
- `evidence.json`: detailed metadata
- `diagnostics.json`: emitted diagnostics
- `gates/*.meta.json`: gate timing/exit info
- `gates/*.json.gz`: structured gate payloads
- `gates/*.out.gz`: raw stdout/stderr
