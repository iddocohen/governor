# Agentic PR Governor (Intent Architecture)

A deterministic validator for GitHub pull requests. Governor evaluates the PR diff against a policy profile, runs ordered gates, and emits an evidence bundle JSON. The new configuration model separates **profiles** (policy + gates) from **intents** (scope + required gates).

## Install (dev)
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Run Governor locally
Provide base/head SHAs (e.g., from `git merge-base` and `git rev-parse HEAD`).
```bash
python -m governor.run --task tasks/SELF-GOVERN.md \
  --base-sha $(git merge-base origin/main HEAD) \
  --head-sha $(git rev-parse HEAD)
```
Optional: specify repo root with `--repo-root <path>`.

## Configuration Overview

### governor.yaml (schema v2)
- Only two top-level keys: `schema_version`, `profiles`.
- Profiles contain `env`, `policies`, and `gates`.
- Gate definitions are structured (kind + cmd).

See `governor.yaml` for the concrete shape.

### intents/self_dogfood.yaml
Intents define:
- `profile`: which profile to use
- `scope`: include/exclude patterns for diff
- `require`: ordered list of gates to run
- `overrides`: deep-merged policy overrides

### tasks/*.md
Each task provides front matter with:
- `version`, `id`, `title`, `intent`, `acceptance_criteria`

Task body text is short prose; no registry is used.

## Evidence (schema v2)
Evidence bundles are written to:
```
.governor/evidence/<TASK_ID>.<RUN_ID>.json
```
Top-level keys are:
- `schema_version`, `run_id`, `timestamp_utc`
- `task`, `profile`, `repo`, `scope`, `policies`
- `gates` (required + results)
- `decision`

## CI Self-Governing
`.github/workflows/governor.yml` runs on every `pull_request`, executes:
```
python -m governor.run --task tasks/SELF-GOVERN.md --base-sha <base> --head-sha <head>
```
It uploads `.governor/evidence/*.json` as artifacts.

