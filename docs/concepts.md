# Concepts

## Filesystem Store

Governor v2 stores all state in `.governor/`:

```text
.governor/
  config.json
  index/
    runs.jsonl
    checkpoints.json
  runs/<YYYY>/<MM>/<run_id>/
    summary.json
    evidence.json
    diagnostics.json
    gates/
      <gate_id>.meta.json
      <gate_id>.json.gz
      <gate_id>.out.gz
```

## Immutable Runs + Atomic Writes

- Each run directory is created in a temp location and then renamed atomically.
- Published run directories are immutable.
- `index/runs.jsonl` is append-only (one summary line per run).
- `index/checkpoints.json` is rewritten atomically.

## Summary vs Evidence vs Raw Artifacts

- `summary.json`: tiny run summary used by `stats` and `compare`.
- `evidence.json`: detailed run metadata (policy, diff summary, gate results, diagnostics summary).
- `diagnostics.json`: normalized diagnostics list.
- `gates/*.out.gz`: raw gate stdout/stderr.
- `gates/*.json.gz`: structured gate output (JSON/JUnit-derived/SARIF JSON when available).

## Determinism Principles

- Stable sorting of targets, diagnostics, and index outputs.
- Pinned tools in `requirements-dev.txt`.
- No templating evaluation side-effects.
- JMESPath-based deterministic expression evaluation for gate decisions.
- `stats` and `compare` operate on summary/index files only.
