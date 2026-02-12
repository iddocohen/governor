# Diagnostics

Governor v2 keeps legacy diagnostics behavior but routes execution through module YAML entries.

## Profiles

Profiles live in `modules/python.yaml.diagnostics_profiles`.

- `minimal`: low noise, high confidence, broad thresholds.
- `default`: recommended day-to-day profile, fails when errors are present.
- `strict`: strongest signal with tighter thresholds than default.

Profile selection source:
1. `.governor/config.json.diagnostics_profile`
2. optional `governor run --profile <name>` per-run override

Explicit failure overrides:
- `.governor/config.json.fatal_categories`
- `.governor/config.json.fatal_codes`

## Migrated Legacy Diagnostics

The following legacy collectors are preserved and now YAML-routed:

- `ruff`
- `complexity`
- `architecture`
- `public_api`
- `junk`
- `duplication`
- `duplicate_functions`
- `duplicate_files`
- `duplicate_folders`
- `suppressions`
- `risk`
- `refactor`

These still emit legacy diagnostic codes (for example `GOV_FILE_LENGTH`, `GOV_COMPLEXITY`, `GOV_RUFF_*`).

## Deterministic Profile Effects

Profile settings deterministically change emitted diagnostics by:
- threshold changes (`warn`/`error` values)
- severity mapping
- `new_only` behavior
- output limit controls (`limits.per_category` + `config.top_n_per_category`)

## Adding a New Diagnostic Rule

1. Implement deterministic collector logic in `lib/governor/diagnostics/`.
2. Register the collector id in module YAML under `diagnostics`.
3. Add profile settings for `minimal/default/strict` in module YAML.
4. Add tests that pin expected codes and severity behavior.

## Suppression / Overrides Policy

Current suppression behavior is deterministic and collector-driven (`suppressions` collector), including justification token checks.
Per-diagnostic runtime suppressions are not exposed as ad hoc CLI flags in v2.
