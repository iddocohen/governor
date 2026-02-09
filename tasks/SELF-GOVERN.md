---
task_id: SELF-GOVERN
title: Self-Govern the Governor repository
risk_level: medium
allowed_paths:
  - lib/
  - tests/
  - tasks/
  - docs/
  - README.md
  - agent.md
  - pyproject.toml
  - requirements-dev.txt
  - .github/workflows/
  - governor.yaml
  - .gitignore
forbidden_paths: []
required_gates:
  - format
  - lint
  - tests
  - ruff_strict
  - docstrings
  - complexity
  - coverage
optional_gates: []
acceptance_criteria:
  - Governor runs in CI and produces evidence
  - New logic has tests
  - Docs updated
  - Variable interpolation works and is documented
outputs: {}
---

The Self-Govern task ensures that changes to the Governor itself obey the rules defined in `agent.md` and this task file. It validates policy compliance, runs configured gates, and writes an evidence bundle for every run.
