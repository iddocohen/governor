# Agentic PR Governor Rules

## Simplicity Rubric
- Keep diffs minimal: prefer the smallest change that satisfies the task.
- Touch as few files as possible; avoid refactors unless required to meet the task or fix a defect the task uncovers.
- Avoid new dependencies; prefer the Python standard library. If a dependency is unavoidable, pin its exact version.
- Prefer short, composable functions with explicit inputs/outputs.
- Avoid slop: remove unused code, keep functions simple, ensure docstrings and tests accompany new public logic.
- Do not add TODO/FIXME/XXX markers, debug prints, or commented-out code blocks in changes.
- New public APIs must include docstrings and type hints; add tests alongside the change.
- Whenever `governor.intent.yaml` changes, update `docs/intent-schema.md` accordingly.
- Diagnostics are compiler-like: emit warnings/notes without modifying code or auto-fixing.
- New suppressions (`# noqa`, ruff ignores) require justification text.

## Testing Rules
- Any new public function or behaviour change requires a deterministic pytest covering the change.
- Tests must not rely on network or nondeterministic timing; seed randomness when used.
- Keep tests fast and self-contained; use fixtures/mocks for git or filesystem interactions.
- Coverage gate runs in CI; maintain or improve coverage when adding behaviour.

## Documentation Rules
- Public functions need docstrings describing inputs, outputs, and side effects.
- Update relevant README/spec/markdown when behaviour changes or new features are added.
- Document assumptions, limitations, and examples for new features.

## Evidence Rules
- Record commands executed and their results (stdout/stderr, exit codes).
- Capture failures as evidence as well as successes.
- Every Governor run must emit a versioned evidence bundle JSON.
- Evidence includes environment notes (OS, Python, tool versions), diagnostics, and any template rendering events.

## PR Review Checklist
- [ ] Change is minimal and scoped to the task.
- [ ] Tests added/updated for all new logic; they pass locally and in CI.
- [ ] Documentation updated (docstrings + markdown) where behaviour changed.
- [ ] Evidence bundle produced; failures are recorded if they occurred.
- [ ] Gates (format, lint, tests) configured and enforced via CI.
