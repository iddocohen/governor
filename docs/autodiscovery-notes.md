# Autodiscovery reconnaissance (Feb 8, 2026)

- Tasks live under `tasks/` as Markdown with YAML front matter (e.g., `tasks/SELF-GOVERN.md`).
- Governor CLI flags in use: `--task`, `--base-sha`, `--head-sha`, `--repo-root` (defaults to `.`), plus `--render-only`.
- Evidence path: `.governor/evidence/<task>.<run>.json`; outputs/context path: `.governor/outputs.json`.
- GitHub Actions workflow: `.github/workflows/governor.yml`, job name `governor`, runs on `pull_request` and uploads evidence + outputs artifacts.
- Config file: `governor.yaml`; package code now under `lib/governor/` with entrypoint `python -m governor.run`.
- Policy/task rules retained: allowed paths include `lib/`, `tests/`, `tasks/`, `docs/`, config, workflows, README, agent.md.
