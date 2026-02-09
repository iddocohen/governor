# Anti-Slop Findings

Recon summary of existing conventions to honor:

- CLI: `python -m governor.run --task <path> --base-sha <sha> --head-sha <sha> [--repo-root <path>]`
- Diff: `compute_diff` uses `git diff` base/head and collects `changed_files`, `total_added/removed`, and changed line numbers.
- Evidence: `.governor/evidence/<task>.<run>.json`; outputs at `.governor/outputs.json`.
- Gates: configured in `governor.yaml` and executed via `run_gates`; diff-scoped gates use `python -m governor.quality_gate`.
- Tooling config: Ruff/Black in `pyproject.toml`; pinned dev deps in `requirements-dev.txt`.
- CI: `.github/workflows/governor.yml` runs on `pull_request` with job `governor`, uploads evidence + outputs, and wires base/head SHAs.
- Tasks: registry in `governor.yaml`, with `SELF-GOVERN` body at `tasks/SELF-GOVERN.md`.
