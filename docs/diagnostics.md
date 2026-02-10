# Diagnostics Model

Governor emits deterministic diagnostics with a compiler-like structure.

Each diagnostic includes:
- `code` (e.g., `GOV_COMPLEXITY`)
- `severity` (`info`, `warn`, `error`)
- `category` (`simplicity`, `maintainability`, `perf`, `docs`, `architecture`, `risk`, `suppressions`, `testing`)
- `location` (file/line/column)
- `message` + `fix` guidance

## Regression-Only Mode
By default (`new_only: true`), diagnostics are computed for both base and head and
only newly introduced diagnostics are reported. Ordering is stable by file/line/code.

## Profiles
Profiles (`minimal`, `default`, `strict`) control thresholds, suppression strictness,
and output limits. Tasks can override the profile via front matter.

## Categories
- **Ruff anti-slop**: simplification, bug patterns, modernization, performance, docs.
- **Complexity**: cyclomatic thresholds and function/file length budgets.
- **Architecture**: import contracts are configured inline in `governor.intent.yaml`.
- **Duplication**: repeated blocks introduced in added lines, plus duplicate files/folders/functions.
- **Public API**: docstrings, type hints, missing tests.
- **Junk markers**: TODO/FIXME, debug prints, commented-out code, broad exceptions.
- **Suppressions**: new `# noqa`, `# type: ignore`, `ruff: noqa`, `pylint: disable`, `fmt: off`,
  and ruff ignore config changes require justification in stricter profiles.
- **Risk**: churn, spread, entropy.
- **Refactor notes**: refactor-like detection and hotspot warnings.
- **Coverage gate policy**: per-profile coverage policy can be minimum threshold or no-decrease.

## Output Limits
Profiles can limit output via `limits.per_category`. Full diagnostics are still recorded
in evidence artifacts; console output and SARIF are truncated.

## Fatal Diagnostics
Diagnostics do not fail the run by default. Intents can set
`diagnostics_fatal` or a `fatal_severity` in a profile to make certain
categories or severities blocking.

## Mutation Testing (Nightly)
Mutation testing runs via a scheduled or manual workflow and uploads results
as artifacts. It is not executed on every PR.
