# Quickstart

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

## Initialize Governor v2

```bash
governor init
```

This creates:

- `.governor/config.json`
- `.governor/index/runs.jsonl`
- `.governor/index/checkpoints.json`
- `modules/python.yaml` (if missing)

## Run on Whole Repo

```bash
governor run .
```

Run with an explicit diagnostics profile for one invocation:

```bash
governor run . --profile strict
```

Expected shape of output:

```text
run_id: <UTCSTAMP_suffix>
X errors, Y warnings, Z info
decision: pass|fail
```

## Run on Specific Paths/Globs

```bash
governor run lib/governor
```

```bash
governor run "tests/**/*.py" "lib/**/*.py"
```

## Include/Exclude Behavior

Filtering is deterministic and configured in `.governor/config.json`:

- include: `include_globs`
- exclude: `exclude_globs`

## Stats, Checkpoint, Compare

```bash
governor stats
governor checkpoint good
latest=$(NO_COLOR=1 governor stats | awk 'NR>3 {print $1}' | tail -n 1)
governor compare good "$latest"
```

## GitHub Actions Snippet

```yaml
name: governor
on:
  pull_request:
jobs:
  governor:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.11"
      - run: python -m venv .venv
      - run: .venv/bin/pip install -r requirements-dev.txt
      - run: .venv/bin/governor init
      - run: .venv/bin/governor run .
      - run: .venv/bin/governor stats
```
