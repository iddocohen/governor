# Agentic PR Governor (MVP)

A minimal, deterministic validator for GitHub pull requests. The Governor evaluates the PR diff against a policy, runs gated tooling (format, lint, tests), and emits an evidence bundle JSON. It also supports safe variable interpolation so one task's outputs can feed another.

## Features
- Diff-based policy evaluation using provided base/head SHAs.
- Allowed/forbidden path checks and max file/line thresholds from `governor.yaml`.
- Optional max-function-length enforcement (AST-based, scoped to changed lines only).
- Docstring required and comment-ratio checks (configurable severity: fail or warn).
- Optional unused detection: functions and files can be flagged with warn/fail severity.
- Duplicate detection for files, functions, and folders (exact-structure match).
- Gate runner for black, ruff, pytest (and optional extra gates).
- Evidence bundle per run: `.governor/evidence/<task>.<run>.json` with commands, results, environment, and rendering events.
- Output store at `.governor/outputs.json` with schema_version and per-task data.
- Safe, minimal template renderer with `{{ outputs["TASK-ID"].key | default("x") }}` syntax.

## Install (dev)
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```
`requirements-dev.txt` includes `-e .` so the `governor` package is installed in editable mode.

## Run Governor locally
Provide base/head SHAs (e.g., from `git merge-base` and `git rev-parse HEAD`).
```bash
python -m governor.run --task tasks/SELF-GOVERN.md \
  --base-sha $(git merge-base origin/main HEAD) \
  --head-sha $(git rev-parse HEAD)
```
Optional: specify repo root if not `.` with `--repo-root <path>`.
- You may pass branch or ref names directly (Governor uses `git diff`): e.g.
  `python -m governor.run --task tasks/SELF-GOVERN.md --base-sha origin/main --head-sha feature/my-branch`.
  Make sure the refs are fetched locally (`git fetch origin main feature/my-branch`).

## Policy config (governor.yaml)
- `max_files_changed`, `max_lines_changed`: global caps on diff size.
- `max_lines_added`, `max_lines_removed`: optional caps for added/removed lines.
- `max_function_lines`: optional limit for Python functions (lines = `end_lineno - lineno + 1`). Only functions touched in the diff are checked. Defaults to `50` for this repo; set to `null` to disable.
- Severity-per-key: keys that support severities accept either a bare value or an object with `value` and `severity` (`warn` or `fail`). If severity is omitted, it defaults to `fail`. Example: `docstring_required: { value: true, severity: warn }`.
- `docstring_required`: require docstrings on functions (supports severity).
- `min_comment_ratio`: optional minimum comment-to-code ratio per changed file (supports severity).
- `detect_unused_functions`: flag functions defined but never referenced in repo (heuristic; supports severity; skips `tests/`).
- `detect_unused_files`: flag changed Python files whose stem is unused elsewhere (heuristic; supports severity; skips `tests/`).
- `detect_duplicate_files`: flag changed files with identical content to another tracked file.
- `detect_duplicate_functions`: flag changed Python functions with identical AST structure to another function.
- `detect_duplicate_folders`: flag changed folders whose full contents match another folder.
- `simplicity`: apply deterministic simplicity limits (max branches, nesting, params, returns, bool ops).
- `evidence_retention`: keep only the newest evidence bundles (max_total/max_per_task).
- `public_api`: require docstrings/type hints/tests for new public symbols (diff-scoped).
- `slop_diff_heuristics`: forbid TODO/FIXME/XXX, debug prints, commented-out code, and duplicate blocks in changed lines.
- `gates`: command strings for format/lint/tests (order matters).
- Optional gates: add `optional_gates` in the task registry; failures become warnings only.

## Task registry (governor.yaml)
- Tasks are defined under `tasks:` in `governor.yaml` and can reuse `task_defaults` and `risk_profiles`.
- Task bodies can be inline (`body: |`) or stored in a separate Markdown file referenced by `body_path`.
- Task specs may override diff budgets and anti-slop settings (`max_lines_*`, `public_api`, `slop_diff_heuristics`) as needed.

Config schema: see `docs/governor-schema.json` (JSON Schema 2020-12). Keep this in sync whenever you add/change config fields.

## Layout
- Library code lives in `lib/governor/`.
- Tasks live in `tasks/`; docs under `docs/`; evidence and outputs under `.governor/` (ignored).

### Make helper
```bash
make govern BASE=<base_sha> HEAD=<head_sha> TASK=tasks/SELF-GOVERN.md
```

## CI Self-Governing
`.github/workflows/governor.yml` runs on every `pull_request` with job `governor`. It checks out with full history, installs pinned tools, and executes:
```
python -m governor.run --task tasks/SELF-GOVERN.md --base-sha ${{ github.event.pull_request.base.sha }} --head-sha ${{ github.event.pull_request.head.sha }}
```
It uploads `.governor/evidence/*.json` and `.governor/outputs.json` as artifacts. Mark the `governor` job status as a required check.

### Task autodiscovery (PR labels)
- Apply a label `govern:TASK-123` to the pull request. The workflow will pick the lexicographically smallest matching label if multiple are present and run `tasks/TASK-123.md`.
- If no govern label is present, the workflow falls back to the `SELF-GOVERN` registry entry with body at `tasks/SELF-GOVERN.md`.

### Slash command triggering (PR comments)
- Comment on the PR: `/govern TASK-123` (also accepts `/govern tasks/TASK-123.md`).
- Only comments on pull requests are honored. The workflow fetches the PR’s base/head SHAs and runs Governor for that task.
- Task ids must resolve to `tasks/<ID>.md`; otherwise the run fails with a clear message.

## Quality gates (default)
- `format`: black --check .
- `lint`: ruff .
- `ruff_strict`: ruff with stricter rule set on changed Python files.
- `docstrings`: ruff docstring rules on changed Python files (severity fail).
- `doc_public_symbols`: AST-based public API hygiene on changed Python files.
- `complexity`: ruff complexity rules on changed Python files.
- `slop_diff_heuristics`: diff-scoped slop guard (TODO/FIXME, debug prints, duplication).
- `tests`: pytest
- `coverage`: pytest with coverage (cov-fail-under=70) across repo.

If a gate fails, see its command above for how to reproduce and fix (e.g., add docstrings, simplify complex functions, increase tests/coverage).

## Outputs and Variables
- Output store: `.governor/outputs.json` (generated, not committed).
- Example entry:
```json
{
  "schema_version": 1,
  "run_id": "2024-01-01T12:00:00Z",
  "outputs": {
    "TASK-001": {"db_url": "postgres://..."}
  }
}
```
- Referencing in templates: `{{ outputs["TASK-001"].db_url }}`
- See `docs/variables-and-interpolation.md` for syntax and safety rules.

## Evidence
Evidence bundles live under `.governor/evidence/` and include:
- task metadata, policy decisions, gate results
- commands run with stdout/stderr and exit codes
- environment (OS, Python, tool versions)
- template rendering events and referenced variables

## Determinism
See `docs/determinism-strategy.md` for how diff-based evaluation, pinned tooling, and environment controls keep runs reproducible.
