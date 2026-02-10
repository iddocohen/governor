# Governor Architecture

Governor is a deterministic, compiler-like harness with two layers:

1. **Gates** — deterministic pass/fail checks (lint, tests, coverage, budgets).
2. **Diagnostics** — deterministic warnings/notes that never modify code and are
   regression-only by default.

## Core Flow
1. Load task front matter (`tasks/*.md`).
2. Load `governor.intent.yaml` and resolve intent + diagnostics profile.
3. Compute diff from base/head SHAs.
4. Apply intent scope to the diff.
5. Render task templates using the outputs store.
6. Run diagnostics (head vs base) and filter to “new-only”.
7. Run gates in configured order.
8. Emit evidence bundle and diagnostics artifacts.

## Determinism
- `PYTHONHASHSEED=0`, `TZ=UTC`, `LC_ALL=C.UTF-8`
- Pinned tooling versions (`requirements-dev.txt`)
- Stable sorting for diagnostics and outputs
