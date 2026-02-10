# Intent YAML Schema

`governor.intent.yaml` is the canonical configuration file. It defines:
- Environment variables for determinism
- Artifact paths
- Gate definitions
- Diagnostics profiles
- Intents (scope + gates + diagnostics selection)

## Minimal Example
```yaml
version: 1

env:
  PYTHONHASHSEED: "0"
  TZ: "UTC"
  LC_ALL: "C.UTF-8"

template_safety:
  forbid_tokens: ["{%", "%}", "{#", "#}"]
  allow_filters: ["default", "lower", "upper", "replace", "tojson"]
  undefined_vars: "error"

paths:
  evidence_dir: ".governor/evidence"
  outputs_path: ".governor/outputs.json"
  sarif_path: ".governor/diagnostics.sarif"

gates:
  tests:
    kind: "shell"
    cmd: "pytest -q"

diagnostics_profiles:
  default:
    new_only: true
    fatal_severity: "none"
    ruff:
      select: ["SIM", "B"]
      ignore: []
      severity: "warn"
      code_severity: {}
    complexity:
      warn: 10
      error: 15
      function_length_warn: 60
      function_length_error: 90
      file_length_warn: 400
      file_length_error: 800
    duplication:
      min_lines: 4
      max_occurrences: 1
      severity: "warn"
    duplicate_files:
      min_lines: 4
      severity: "warn"
    duplicate_functions:
      min_lines: 4
      severity: "warn"
    duplicate_folders:
      min_files: 2
      severity: "warn"
    public_api:
      docstring: "warn"
      type_hints: "warn"
      require_tests: "warn"
    junk_markers:
      todo: "warn"
      debug_print: "warn"
      commented_code: "warn"
      broad_exception: "warn"
    suppression:
      require_justification: true
      justification_token: "justification:"
      severity: "warn"
    architecture:
      severity: "warn"
      rules:
        - id: "core_no_tests_import"
          description: "Governor core must not import test modules"
          sources: ["lib/governor/**"]
          forbid_imports: ["tests", "pytest"]
    risk:
      churn_file_warn: 200
      churn_file_error: 400
      spread_warn: 15
      spread_error: 30
      dir_spread_warn: 6
      dir_spread_error: 12
      entropy_warn: 1.3
      entropy_error: 2.2
      severity: "warn"
    refactor:
      enable: true
      severity: "info"
    hotspots: ["lib/**"]
    limits:
      per_category: 10
    coverage:
      mode: "min"       # "min" or "no_decrease"
      threshold: 70     # used when mode=min
      allow_drop: 0.0   # used when mode=no_decrease
      include: ["lib", "tests"]

intents:
  self_dogfood:
    description: "Self-govern the repo"
    scope:
      include: ["lib/**", "tests/**"]
      exclude: [".governor/**"]
    gates: ["tests"]
    diagnostics_profile: "default"
    diagnostics_fatal:
      categories: []
      codes: []
    diff_budgets:
      max_files_changed: 25
      max_lines_changed: 800
      max_lines_added: 600
      max_lines_removed: 600
    allowed_paths: []
    forbidden_paths: []
```
