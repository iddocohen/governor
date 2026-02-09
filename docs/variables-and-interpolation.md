# Variables and Interpolation

Governor renders task body and acceptance criteria using a minimal template system.

## Allowed syntax
```
{{ outputs["TASK-ID"].key }}
{{ outputs["TASK-ID"].key | default("x") }}
{{ outputs["TASK-ID"].key | lower }}
```

## Safety rules (template_safety policy)
The `template_safety` policy in `governor.yaml` enforces:
- Block tags are forbidden (`{% %}`, `{# #}`)
- Allowed filters: `default`, `lower`, `upper`, `replace`, `tojson`
- Undefined variables cause errors

These rules are validated by the `safe_interpolation` gate.
