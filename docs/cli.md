# CLI Reference

## `governor init`

Initialize `.governor/` and module defaults.

```bash
governor init
```

Exit codes:
- `0`: success
- `1`: validation/runtime error

## Help Alias (`help`)

Governor supports `help` as a shorthand for `--help` at top-level and command-level:

```bash
governor help
governor stats help
governor export help
governor export config help
governor help stats
```

## `governor run <glob...|paths...> [--profile <name>] [--baseline <ref>]`

Run module gates and diagnostics on selected targets.

```bash
governor run .
governor run lib/governor
governor run "tests/**/*.py"
governor run . --profile strict
governor run . --profile strict --baseline good
```

Output:
- `run_id: ...`
- diagnostics summary (`X errors, Y warnings, Z info`)
- final decision (`pass|fail`)

Notes:
- `--profile` overrides `.governor/config.json.diagnostics_profile` for this run only.
- The override is not persisted to config.
- `--baseline` resolves a run id or checkpoint label and enables baseline-aware checks:
  coverage `no_decrease` and diagnostics `new_only` are compared against the baseline run.

Exit codes:
- `0`: decision is `pass`
- `1`: decision is `fail` or runtime error

## `governor checkpoint <label> [--run <id_or_label>]`

Map a label to a run id.

```bash
governor checkpoint good
governor checkpoint baseline --run 20260211T134823Z_dc5a4c8
```

If `--run` is omitted, latest run from index is used.

## `governor compare <x> <y>`

Compare two run summaries (labels or run ids).

```bash
governor compare good 20260211T134823Z_dc5a4c8
```

Deltas shown:
- errors/warnings/info
- gate pass/fail
- files/lines budget actuals
- coverage delta when both summaries provide coverage

## `governor stats [label|run_id] [detail]`

Without argument: table from `index/runs.jsonl`.
The table includes checkpoint metadata:
- `checkpoint`: `yes` if one or more labels map to the run, else `no`
- `labels`: comma-separated checkpoint labels, or `-`

```bash
governor stats
```

With argument: detail from `summary.json`.
Detail output includes:
- checkpoint + labels
- gate result lines (status/exit/duration/cmd)
- diagnostics entries (severity, code, category, location, message, fix)

```bash
governor stats good
governor stats 20260211T134823Z_dc5a4c8
governor stats 20260211T134823Z_dc5a4c8 detail
```

Delete stats/artifacts for a run (by run id or label):

```bash
governor stats --delete good
governor stats --delete 20260211T134823Z_dc5a4c8
```

Delete multiple runs by run-id glob pattern:

```bash
governor stats --delete "*_dc5a4c8"
```

Use quotes around globs on POSIX shells so the pattern is passed to Governor.
Glob patterns also match checkpoint labels (for example `governor stats --delete "release-*"`).

## `governor config`

Show the effective run configuration as a deterministic table, including source precedence.

```bash
governor config
```

Table columns:
- `key`: resolved configuration field
- `effective`: value that would be used by `governor run`
- `source`: where that value came from (`config` or module YAML)

## `governor export config [--output <path>]`

Export `.governor/config.json`.

```bash
governor export config
governor export config --output /tmp/config.json
```

## `governor import config <path>`

Import config JSON and atomically replace `.governor/config.json`.

```bash
governor import config /tmp/config.json
```

## Stable Output Guarantees

- Deterministic row ordering in `stats`.
- Deterministic key ordering in stored JSON/JSONL.
- `compare` reads summaries only and prints stable field ordering.

## Color Output

- `governor stats` uses color automatically on interactive terminals.
- Works on POSIX terminals and Windows terminals with ANSI support.
- Set `NO_COLOR=1` to disable color.
- Set `FORCE_COLOR=1` to force color output.
