# Modules (Authoring Guide)

A module is YAML that defines:
- `gates`: hard pass/fail checks
- `diagnostics`: collector pipeline entries
- `diagnostics_profiles`: module-specific settings for `minimal/default/strict`

Default module path: `modules/python.yaml`.
Canonical schema path: `modules/python.schema.yaml`.

`governor init` and `governor run` ensure the schema file exists and refresh it to the latest
canonical content.

## Module Schema

```yaml
schema_version: 1
module_name: python
gates:
  - id: budgets
    kind: python
    runner: budget
    command: []
    structured_output:
      format: json
      source: inline
  - id: ruff
    kind: shell
    command: [ruff, check, --output-format, json, '{python_targets}']
    structured_output:
      format: json
      source: stdout
    pass_when:
      expression: length(@) == `0`
      missing: false
diagnostics:
  - id: complexity
    collector: complexity
    mode: dual
    profiles: [minimal, default, strict]
diagnostics_profiles:
  default:
    new_only: true
    fatal_severity: none
    complexity:
      warn: 10
      error: 15
```

## Gate Types

- `kind: shell`: executes command list with placeholders:
  - `{targets}` expands to selected targets
  - `{python_targets}` expands to filtered Python targets
  - `{pyright_targets}` expands to profile-configured pyright paths (or python targets)
  - `{coverage_include_args}` expands to deterministic `--cov=<path>` arguments
  - `{run_dir}` expands to temporary run artifact directory
- `kind: python`: built-in deterministic runner.
  - current built-ins: `runner: budget`, `runner: coverage`

Gate execution order is configured in `.governor/config.json.gate_order`.

## Structured Output Formats

`structured_output.format` supports:
- `json`
- `sarif` (JSON document)
- `junit` (XML file parsed to deterministic JSON facts)

`structured_output.source` supports:
- `stdout`
- `file`
- `inline` (runner-provided)

## Evaluator Syntax (JMESPath)

`pass_when.expression` uses deterministic JMESPath boolean/comparison semantics.

Examples:
- `length(@) == `0``
- `tests.failures == `0` && tests.errors == `0``
- `coverage.percent >= `85``

Missing-path behavior:
- `missing: false` -> missing resolves as failed condition
- `missing: error` -> missing raises evaluator error and fails gate

## Fully Worked Example (`modules/python.yaml`)

```yaml
schema_version: 1
module_name: python
gates:
  - id: budgets
    kind: python
    runner: budget
    command: []
    structured_output:
      format: json
      source: inline
  - id: ruff
    kind: shell
    command: [ruff, check, --output-format, json, '{python_targets}']
    structured_output:
      format: json
      source: stdout
    pass_when:
      expression: length(@) == `0`
      missing: false
  - id: pytest
    kind: shell
    command:
      [
        pytest,
        -q,
        --junitxml,
        '{run_dir}/pytest.junit.xml',
        '{coverage_include_args}',
        --cov-report=json:{run_dir}/coverage.json,
      ]
    structured_output:
      format: junit
      source: file
      path: '{run_dir}/pytest.junit.xml'
    pass_when:
      expression: tests.failures == `0` && tests.errors == `0`
      missing: error
  - id: pyright
    kind: shell
    command: [pyright, --outputjson, '{pyright_targets}']
    structured_output:
      format: json
      source: stdout
    pass_when:
      expression: summary.errorCount == `0`
      missing: error
  - id: coverage
    kind: python
    runner: coverage
    command: []
    structured_output:
      format: json
      source: inline
    pass_when:
      expression: passed == `true`
      missing: error
diagnostics:
  - id: ruff
    collector: ruff
    mode: dual
  - id: complexity
    collector: complexity
    mode: dual
diagnostics_profiles:
  default:
    new_only: true
    fatal_severity: none
    ruff:
      select: [SIM, C4, B, UP, PERF, D]
```

How evaluation works:
1. `ruff` gate captures JSON list of findings from stdout.
2. Expression `length(@) == 0` must be true to pass.
3. `pyright` gate captures JSON and checks `summary.errorCount == 0`.
4. `pytest` gate captures JUnit XML and also writes `{run_dir}/coverage.json`.
5. `coverage` runner reads coverage JSON, applies profile policy, and emits `percent/mode/passed`.

## Adding a New Gate

1. Add gate entry in module YAML.
2. Choose deterministic structured output.
3. Add `pass_when` expression.
4. Add gate id to `.governor/config.json.gate_order`.

## Adding a New Diagnostic

1. Implement/identify collector function in `lib/governor/diagnostics/`.
2. Add diagnostics entry in module YAML with collector id and `mode`.
3. Add per-profile settings in `diagnostics_profiles.<profile>`.

## Mapping Tool Outputs to Facts

- Keep raw output in `gates/<id>.out.gz`.
- Store structured facts in `gates/<id>.json.gz`.
- Write expressions against structured facts only.

## Versioning and Compatibility

- Module schema is versioned with `schema_version`.
- Introduce new schema versions only for incompatible structure changes.
- Keep existing collector ids stable when possible.
