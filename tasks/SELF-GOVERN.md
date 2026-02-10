---
version: 1
id: "SELF-GOVERN"
title: "Self-Govern the Governor repository"
intent: "self_dogfood"
diagnostics_profile: "default"
diagnostics_enforce: false
acceptance_criteria:
  - "Governor runs in CI and produces evidence"
  - "New logic has tests"
  - "Docs updated"
  - "Variable interpolation works and is documented"
---
This task validates Governor changes against `agent.md`, the intent in
`governor.intent.yaml`, and the diagnostics/gates configured there. It
ensures the self-dogfooding workflow remains deterministic and evidence
is written for each run.
