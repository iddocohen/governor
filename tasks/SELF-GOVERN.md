---
version: 1
id: "SELF-GOVERN"
title: "Self-Govern the Governor repository"
intent: "self_dogfood"
acceptance_criteria:
  - "Governor runs in CI and produces evidence"
  - "New logic has tests"
  - "Docs updated"
  - "Variable interpolation works and is documented"
---
This task validates Governor changes against `agent.md`, the intent in
`intents/self_dogfood.yaml`, and the policies and gates in `governor.yaml`.
It ensures the self-dogfooding workflow remains deterministic and evidence
is written for each run.
