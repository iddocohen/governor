# Determinism Strategy

The Governor favours deterministic inputs and acceptance criteria over deterministic generation.

- **Diff-driven evaluation**: The Governor computes the PR diff between the provided base and head SHAs, and all policy checks reference that deterministic snapshot instead of local workspace state.
- **Pinned tooling**: CI installs an exact Python version and exact versions of black, ruff, pytest, and PyYAML to avoid drift.
- **Environment control**: CI sets `PYTHONHASHSEED=0`, `TZ=UTC`, and `LC_ALL=C.UTF-8` for reproducible hashing, timestamps, and locale-sensitive behaviour.
- **Evidence bundle**: Each run writes `.governor/evidence/<task>.<run>.json` containing tool versions, commands, and results so outcomes can be reproduced or audited.
- **Explicit failures**: Missing SHAs, undefined template variables, and unsupported template constructs fail fast to avoid silent divergence.
