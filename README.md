# Governor — Deterministic PR Harness

Governor is a deterministic, compiler-like harness for PRs. It runs **gates**
(pass/fail) and emits **diagnostics** (warnings/notes) without modifying code.
By default, diagnostics are **regression-only** (new issues introduced by the PR).

## Install (dev)
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Run locally
```bash
python -m governor --task tasks/SELF-GOVERN.md \
  --base-sha $(git merge-base origin/main HEAD) \
  --head-sha $(git rev-parse HEAD)
```

## Configuration
- **Intent config**: `governor.intent.yaml`
- **Tasks**: `tasks/*.md` (YAML front matter)
- **Architecture contracts**: `docs/architecture-contracts.yaml`

Task front matter can override diagnostics behavior with:
- `diagnostics_profile: minimal|default|strict`
- `diagnostics_enforce: true|false`

See:
- `docs/architecture.md`
- `docs/intent-schema.md`
- `docs/diagnostics.md`
- `docs/variables-and-interpolation.md`
- `docs/running.md`

## Evidence & Artifacts
Evidence bundles are written to:
```
.governor/evidence/<TASK_ID>.<RUN_ID>.json
```
Diagnostics SARIF is written to:
```
.governor/diagnostics.sarif
```
