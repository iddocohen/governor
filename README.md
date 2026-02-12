# Governor v2

Governor v2 is a deterministic, filesystem-backed quality harness for code changes.
It runs YAML-defined gates and diagnostics, stores immutable run artifacts under `.governor/`, and supports fast summary operations (`stats`, `compare`, `checkpoint`) without parsing raw logs.

## 5-Minute Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

```bash
governor init
governor run .
governor run . --profile strict
governor stats
governor checkpoint good
latest=$(NO_COLOR=1 governor stats | awk 'NR>3 {print $1}' | tail -n 1)
governor compare good "$latest"
```

Example output (shortened):

```text
$ governor run .
run_id: 20260211T134823Z_dc5a4c8
8 errors, 24 warnings, 0 info
decision: fail

$ governor stats
Runs: 1
run_id                   decision  err  warn  info  gates(pass/fail)  checkpoint  labels
-----------------------  --------  ---  ----  ----  ----------------  ----------  ------
20260211T134823Z_dc5a4c8 fail      8    24    0     1/2               no          -
```

## What Is New in v2

- Filesystem store (no SQLite) in `.governor/`
- Immutable run directories + append-only `index/runs.jsonl`
- YAML modules in `modules/*.yaml` for gates + diagnostics
- Deterministic JMESPath-based evaluator (no Jinja templating)
- Config import/export as JSON
- Single runtime policy file: `.governor/config.json`
- Module-owned diagnostics profiles in `modules/python.yaml`

## Docs

- `docs/index.md`
- `docs/quickstart.md`
- `docs/concepts.md`
- `docs/cli.md`
- `docs/config.md`
- `docs/modules.md`
- `docs/diagnostics.md`
- `docs/troubleshooting.md`
