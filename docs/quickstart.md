# Quickstart

## Install

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

Using `uv` in this repository:

```bash
uv sync --extra python-module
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

Run against a baseline checkpoint:

```bash
governor checkpoint good
governor run . --profile strict --baseline good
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

## Use Governor From Another Repository With uv

```bash
cd /path/to/target-repo
uv init --python 3.11
uv add --dev "governor[python-module] @ git+https://github.com/<ORG>/<REPO>.git@<TAG_OR_SHA>"
uv run governor init
uv run governor run . --profile strict
```

One-off alternative (ephemeral env, no dependency changes in target repo):

```bash
uvx --from "git+https://github.com/<ORG>/<REPO>.git@<TAG_OR_SHA>" \
  --with ruff==0.1.7 --with pytest==7.4.4 --with pytest-cov==4.1.0 --with pyright==1.1.352 \
  governor run . --profile strict
```
