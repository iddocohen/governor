# Running Governor

## Local
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt

python -m governor --task tasks/SELF-GOVERN.md \
  --base-sha $(git merge-base origin/main HEAD) \
  --head-sha $(git rev-parse HEAD)
```

## CI
The GitHub Actions workflow runs Governor on every pull request using
`tasks/SELF-GOVERN.md` and uploads evidence, SARIF, and outputs as artifacts.

## Task Overrides
Tasks can override diagnostics behavior via front matter:
- `diagnostics_profile`: `minimal`, `default`, or `strict`
- `diagnostics_enforce`: `true` to fail the run on warnings/errors
