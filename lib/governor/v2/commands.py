"""Command handlers for Governor v2 CLI."""

from __future__ import annotations

import fnmatch
import json
from pathlib import Path
from typing import Any

from governor.v2.config import (
    DEFAULT_CONFIG_PATH,
    ConfigValidationError,
    ensure_default_files,
    load_config,
    merged_policy,
    save_config,
)
from governor.v2.fs import atomic_write_json
from governor.v2.module import ensure_default_module, load_module
from governor.v2.module_schema import ensure_module_yaml_schema, schema_path_for_module
from governor.v2.run import run
from governor.v2.store import GovernorStore
from governor.v2.terminal import TerminalStyle


def init(repo_root: Path) -> str:
    """Initialize filesystem-backed Governor store and defaults."""
    store = GovernorStore(repo_root)
    store.ensure_layout()
    ensure_default_files(repo_root)

    config = load_config(repo_root / DEFAULT_CONFIG_PATH)
    module_path = repo_root / config["module_path"]
    ensure_default_module(module_path)
    ensure_module_yaml_schema(schema_path_for_module(module_path))
    return "Initialized Governor v2 store in .governor/"


def run_command(
    repo_root: Path,
    targets: list[str],
    *,
    profile: str | None = None,
    baseline: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Execute one v2 run."""
    store = GovernorStore(repo_root)
    store.ensure_layout()
    ensure_default_files(repo_root)
    config = load_config(repo_root / DEFAULT_CONFIG_PATH)
    module_path = repo_root / str(config["module_path"])
    ensure_default_module(module_path)
    ensure_module_yaml_schema(schema_path_for_module(module_path))
    module = load_module(module_path)
    if profile is not None:
        available = sorted(module.diagnostics_profiles.keys())
        if profile not in available:
            options = ", ".join(available) if available else "<none>"
            raise RuntimeError(
                f"Unknown diagnostics profile '{profile}'. Available profiles: {options}"
            )
        config = {**config, "diagnostics_profile": profile}
    baseline_run_id = store.resolve_run_ref(baseline) if baseline else None
    return run(
        repo_root=repo_root,
        store=store,
        config=config,
        module=module,
        targets=targets,
        baseline_run_id=baseline_run_id,
    )


def export_config(repo_root: Path, output: str | None) -> str:
    """Export v2 config JSON."""
    config = load_config(repo_root / DEFAULT_CONFIG_PATH)
    payload = json.dumps(config, indent=2, sort_keys=True)
    if output:
        path = repo_root / output
        atomic_write_json(path, config)
        return f"Exported config to {output}"
    return payload


def import_config(repo_root: Path, config_path: str) -> str:
    """Import v2 config JSON and replace store config atomically."""
    source = repo_root / config_path
    with source.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ConfigValidationError("Imported config must be a JSON object")
    save_config(payload, repo_root / DEFAULT_CONFIG_PATH)
    return f"Imported config from {config_path}"


def checkpoint(repo_root: Path, label: str, run_id: str | None) -> str:
    """Set checkpoint label to latest or explicit run id."""
    store = GovernorStore(repo_root)
    store.ensure_layout()
    resolved_run = run_id or store.latest_run_id()
    if not resolved_run:
        raise RuntimeError("No runs found for checkpoint")
    resolved_run = store.resolve_run_ref(resolved_run)
    store.set_checkpoint(label, resolved_run)
    return f"Checkpoint '{label}' -> {resolved_run}"


def _labels_by_run(checkpoints: dict[str, str]) -> dict[str, list[str]]:
    by_run: dict[str, list[str]] = {}
    for label, run_id in sorted(checkpoints.items()):
        by_run.setdefault(run_id, []).append(label)
    return by_run


def _is_glob_pattern(value: str) -> bool:
    return any(token in value for token in ["*", "?", "["])


def _stats_decision(value: str, style: TerminalStyle) -> str:
    if value == "pass":
        return style.green(value)
    return style.red(value)


def _stats_severity(value: str, style: TerminalStyle) -> str:
    if value == "error":
        return style.red(value)
    if value == "warn":
        return style.yellow(value)
    if value == "info":
        return style.blue(value)
    return value


def _format_cell(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, list):
        if not value:
            return "-"
        return ", ".join(str(item) for item in value)
    return str(value)


def _to_float(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _format_percent(value: Any) -> str:
    numeric = _to_float(value)
    if numeric is None:
        return "-"
    return f"{numeric:.2f}"


def _diagnostic_sort_key(item: dict[str, Any]) -> tuple[Any, ...]:
    severity = str(item.get("severity") or "")
    severity_rank = {"error": 0, "warn": 1, "info": 2}.get(severity, 3)
    location = item.get("location") or {}
    if not isinstance(location, dict):
        location = {}
    return (
        severity_rank,
        str(item.get("category") or ""),
        str(location.get("path") or ""),
        int(location.get("line") or 0),
        int(location.get("column") or 0),
        str(item.get("code") or ""),
        str(item.get("message") or ""),
    )


def _format_location(value: Any) -> str:
    if not isinstance(value, dict):
        return "-"
    path = str(value.get("path") or "").strip()
    if not path:
        return "-"
    line = value.get("line")
    column = value.get("column")
    if line is None:
        return path
    if column is None:
        return f"{path}:{line}"
    return f"{path}:{line}:{column}"


def _format_run_detail(
    summary: dict[str, Any],
    *,
    run_id: str,
    labels_text: str,
    checkpoint_text: str,
    style: TerminalStyle,
    diagnostics_items: list[dict[str, Any]],
    gate_meta_items: list[dict[str, Any]],
    evidence: dict[str, Any],
) -> str:
    decision_text = _stats_decision(summary["decision"], style)
    errors = summary["counts"]["errors"]
    warnings = summary["counts"]["warnings"]
    infos = summary["counts"]["info"]

    errors_text = style.red(str(errors)) if errors else style.green(str(errors))
    warnings_text = style.yellow(str(warnings)) if warnings else style.dim(str(warnings))
    info_text = style.blue(str(infos)) if infos else style.dim(str(infos))
    checkpoint_colored = (
        style.cyan(checkpoint_text) if checkpoint_text == "yes" else checkpoint_text
    )
    labels_colored = style.magenta(labels_text) if labels_text != "-" else labels_text

    lines = [
        style.bold("Run Details"),
        f"run_id: {summary['run_id']}",
        f"baseline_run_id: {summary.get('baseline_run_id', '-') or '-'}",
        f"timestamp: {summary.get('timestamp_utc', '-')}",
        f"module: {summary.get('module_name', '-')}",
        f"decision: {decision_text}",
        f"profile: {summary['diagnostics_profile']}",
        f"checkpoint: {checkpoint_colored}",
        f"labels: {labels_colored}",
        (
            "counts: "
            f"errors={errors_text} "
            f"warnings={warnings_text} "
            f"info={info_text}"
        ),
        ("gates: " f"pass={summary['gates']['pass']} fail={summary['gates']['fail']}"),
        (
            "budgets: "
            f"files={summary['budgets']['actual']['files_changed']} "
            f"added={summary['budgets']['actual']['lines_added']} "
            f"deleted={summary['budgets']['actual']['lines_deleted']}"
        ),
    ]
    coverage = summary.get("coverage")
    if isinstance(coverage, dict) and coverage.get("percent") is not None:
        lines.append(
            "coverage: "
            f"percent={_format_percent(coverage.get('percent'))} "
            f"mode={coverage.get('mode', '-')}"
        )

    targets = summary.get("targets") or evidence.get("targets") or []
    if isinstance(targets, list):
        lines.append(f"targets: {len(targets)}")

    diff = evidence.get("diff") if isinstance(evidence, dict) else None
    if isinstance(diff, dict):
        changed_files = diff.get("changed_files") or []
        if isinstance(changed_files, list):
            lines.append(
                "diff: "
                f"changed_files={len(changed_files)} "
                f"added={diff.get('total_added', 0)} "
                f"deleted={diff.get('total_removed', 0)}"
            )

    summary_gate_results = (summary.get("gates") or {}).get("results") or []
    gate_meta_by_id = {
        str(item.get("gate_id")): item for item in gate_meta_items if isinstance(item, dict)
    }
    if isinstance(summary_gate_results, list) and summary_gate_results:
        lines.append("gate_results:")
        for gate_item in sorted(
            [item for item in summary_gate_results if isinstance(item, dict)],
            key=lambda item: str(item.get("gate_id", "")),
        ):
            gate_id = str(gate_item.get("gate_id") or "")
            status = str(gate_item.get("status") or "-")
            status_text = style.green(status) if status == "pass" else style.red(status)
            exit_code = gate_item.get("exit_code", "-")
            duration_ms = gate_item.get("duration_ms", "-")
            line = (
                f"- {gate_id} | status={status_text} "
                f"exit={exit_code} duration_ms={duration_ms}"
            )
            meta = gate_meta_by_id.get(gate_id) or {}
            cmd = meta.get("cmd")
            if isinstance(cmd, list) and cmd:
                line += f" | cmd={' '.join(str(part) for part in cmd)}"
            lines.append(line)

    sorted_diags = sorted(
        [item for item in diagnostics_items if isinstance(item, dict)],
        key=_diagnostic_sort_key,
    )
    lines.append(f"diagnostics_total: {len(sorted_diags)}")
    if sorted_diags:
        lines.append("diagnostics:")
        for item in sorted_diags:
            severity = str(item.get("severity") or "info")
            severity_text = _stats_severity(severity, style)
            code = str(item.get("code") or "-")
            category = str(item.get("category") or "-")
            location = _format_location(item.get("location"))
            message = str(item.get("message") or "").strip()
            fix = str(item.get("fix") or "").strip()

            diag_line = f"- {severity_text} {code} [{category}] {location} | {message}"
            if fix:
                diag_line += f" | fix: {fix}"
            lines.append(diag_line)

            evidence_items = item.get("evidence") or []
            if isinstance(evidence_items, list) and evidence_items:
                evidence_text = ", ".join(str(value) for value in evidence_items)
                lines.append(f"  evidence: {evidence_text}")

    if not diagnostics_items and run_id:
        lines.append("diagnostics: -")

    return "\n".join(lines)


def _config_source_map() -> dict[str, str]:
    return {
        "include_globs": "config.include_globs",
        "exclude_globs": "config.exclude_globs",
        "max_files_changed": "config.max_files_changed",
        "max_lines_added": "config.max_lines_added",
        "max_lines_deleted": "config.max_lines_deleted",
        "module_name": "config.module_name",
        "module_path": "config.module_path",
        "gate_order": "config.gate_order",
        "diagnostics_profile": "config.diagnostics_profile",
        "fatal_categories": "config.fatal_categories",
        "fatal_codes": "config.fatal_codes",
        "path_allowed": "config.path_allowed",
        "path_forbidden": "config.path_forbidden",
        "top_n_per_category": "config.top_n_per_category",
    }


def _config_rows(
    config: dict[str, Any],
    module_name: str,
    gate_ids: list[str],
    diagnostic_ids: list[str],
    diagnostics_profiles: dict[str, dict[str, Any]],
) -> list[tuple[str, Any, str]]:
    effective = merged_policy(config)
    sources = _config_source_map()
    selected_profile = str(effective["diagnostics_profile"])
    profile_settings = diagnostics_profiles.get(selected_profile) or {}
    profile_keys = sorted(profile_settings.keys()) if isinstance(profile_settings, dict) else []

    return [
        ("config_schema_version", config["schema_version"], ".governor/config.json"),
        ("module_name", effective["module_name"], sources["module_name"]),
        ("module_path", effective["module_path"], sources["module_path"]),
        ("module_name_resolved", module_name, effective["module_path"]),
        ("gate_order", effective["gate_order"], sources["gate_order"]),
        ("module_gate_ids", gate_ids, effective["module_path"]),
        ("module_diagnostic_ids", diagnostic_ids, effective["module_path"]),
        ("include_globs", effective["include_globs"], sources["include_globs"]),
        ("exclude_globs", effective["exclude_globs"], sources["exclude_globs"]),
        ("max_files_changed", effective["max_files_changed"], sources["max_files_changed"]),
        ("max_lines_added", effective["max_lines_added"], sources["max_lines_added"]),
        ("max_lines_deleted", effective["max_lines_deleted"], sources["max_lines_deleted"]),
        ("diagnostics_profile", selected_profile, sources["diagnostics_profile"]),
        (
            "diagnostics_profile_keys",
            profile_keys,
            f"module.diagnostics_profiles.{selected_profile}",
        ),
        ("fatal_categories", effective["fatal_categories"], sources["fatal_categories"]),
        ("fatal_codes", effective["fatal_codes"], sources["fatal_codes"]),
        ("path_allowed", effective["path_allowed"], sources["path_allowed"]),
        ("path_forbidden", effective["path_forbidden"], sources["path_forbidden"]),
        ("top_n_per_category", effective["top_n_per_category"], sources["top_n_per_category"]),
    ]


def _config_table(rows: list[tuple[str, Any, str]], style: TerminalStyle) -> str:
    headers = ["key", "effective", "source"]
    text_rows = [[key, _format_cell(value), source] for key, value, source in rows]
    widths = [len(header) for header in headers]
    for row in text_rows:
        for idx, value in enumerate(row):
            widths[idx] = max(widths[idx], len(value))

    def _fmt(values: list[str]) -> str:
        return "  ".join(value.ljust(widths[idx]) for idx, value in enumerate(values))

    header_line = style.bold(style.cyan(_fmt(headers)))
    divider = style.dim("  ".join("-" * width for width in widths))

    rendered = [style.bold("Effective Governor Configuration"), header_line, divider]
    for row in text_rows:
        source = row[2]
        source_colored = source
        if source.startswith("module."):
            source_colored = style.magenta(source)
        elif source.startswith("config."):
            source_colored = style.blue(source)
        elif source.endswith(".yaml"):
            source_colored = style.yellow(source)
        rendered.append(_fmt([row[0], row[1], source_colored]))
    return "\n".join(rendered)


def show_config(repo_root: Path, *, color: bool = False) -> str:
    """Render effective configuration for users in a deterministic table."""
    ensure_default_files(repo_root)
    config = load_config(repo_root / DEFAULT_CONFIG_PATH)
    effective = merged_policy(config)
    ensure_default_module(repo_root / effective["module_path"])
    module = load_module(repo_root / effective["module_path"])

    rows = _config_rows(
        config=config,
        module_name=module.module_name,
        gate_ids=sorted(module.gates.keys()),
        diagnostic_ids=sorted(item.diagnostic_id for item in module.diagnostics),
        diagnostics_profiles=module.diagnostics_profiles,
    )
    style = TerminalStyle(enabled=color)
    return _config_table(rows, style)


def _stats_table(
    entries: list[dict[str, Any]],
    labels_by_run: dict[str, list[str]],
    style: TerminalStyle,
) -> str:
    headers = [
        "run_id",
        "profile",
        "decision",
        "err",
        "warn",
        "info",
        "cov%",
        "gates(pass/fail)",
        "checkpoint",
        "labels",
    ]

    rows: list[list[str]] = []
    for item in entries:
        labels = labels_by_run.get(item["run_id"], [])
        labels_text = ", ".join(labels) if labels else "-"
        checkpoint_text = "yes" if labels else "no"
        rows.append(
            [
                str(item["run_id"]),
                str(item.get("diagnostics_profile") or "-"),
                str(item["decision"]),
                str(item["errors"]),
                str(item["warnings"]),
                str(item["info"]),
                _format_percent(item.get("coverage_percent")),
                f"{item['gates_pass']}/{item['gates_fail']}",
                checkpoint_text,
                labels_text,
            ]
        )

    widths = [len(header) for header in headers]
    for row in rows:
        for idx, value in enumerate(row):
            widths[idx] = max(widths[idx], len(value))

    def _fmt(values: list[str]) -> str:
        padded = [value.ljust(widths[idx]) for idx, value in enumerate(values)]
        return "  ".join(padded)

    header_line = style.bold(style.cyan(_fmt(headers)))
    divider = style.dim("  ".join("-" * width for width in widths))

    output_rows: list[str] = [style.bold(f"Runs: {len(rows)}"), header_line, divider]
    for row in rows:
        line = _fmt(row)
        decision = row[2]
        if decision == "pass":
            line = style.green(line)
        elif decision == "fail":
            line = style.red(line)
        output_rows.append(line)
    return "\n".join(output_rows)


def stats(
    repo_root: Path,
    ref: str | None,
    *,
    color: bool = False,
    delete_ref: str | None = None,
) -> str:
    """Render run stats table or one run detail."""
    store = GovernorStore(repo_root)
    store.ensure_layout()
    style = TerminalStyle(enabled=color)
    labels_by_run = _labels_by_run(store.checkpoints())

    if ref and delete_ref:
        raise RuntimeError("Use either stats <ref> or stats --delete <ref>, not both.")

    if delete_ref:
        if _is_glob_pattern(delete_ref):
            checkpoints = store.checkpoints()
            run_ids = sorted(
                {
                    str(entry["run_id"])
                    for entry in store.load_run_index()
                    if fnmatch.fnmatch(str(entry["run_id"]), delete_ref)
                }
            )
            run_ids.extend(
                [
                    run_id
                    for label, run_id in sorted(checkpoints.items())
                    if fnmatch.fnmatch(label, delete_ref) or fnmatch.fnmatch(run_id, delete_ref)
                ]
            )
            run_ids = sorted(set(run_ids))
            if not run_ids:
                raise RuntimeError(f"No runs matched delete pattern: {delete_ref}")

            lines = [f"Deleted runs: {len(run_ids)}"]
            for run_id in run_ids:
                _deleted_id, removed_labels = store.delete_run(run_id)
                labels_text = ", ".join(removed_labels) if removed_labels else "-"
                lines.append(f"- {run_id} | labels_removed={labels_text}")
            lines.append(f"Remaining runs: {len(store.load_run_index())}")
            return "\n".join(lines)

        run_id, removed_labels = store.delete_run(delete_ref)
        labels_text = ", ".join(removed_labels) if removed_labels else "-"
        remaining = len(store.load_run_index())
        return (
            f"Deleted stats for run_id: {run_id}\n"
            f"Removed checkpoint labels: {labels_text}\n"
            f"Remaining runs: {remaining}"
        )

    if ref:
        run_id = store.resolve_run_ref(ref)
        summary = store.load_summary(run_id)
        evidence = store.load_evidence(run_id)
        diagnostics_items = store.load_diagnostics(run_id)
        gate_meta_items = store.load_gate_meta(run_id)
        labels = labels_by_run.get(run_id, [])
        labels_text = ", ".join(labels) if labels else "-"
        checkpoint_text = "yes" if labels else "no"
        return _format_run_detail(
            summary,
            run_id=run_id,
            labels_text=labels_text,
            checkpoint_text=checkpoint_text,
            style=style,
            diagnostics_items=diagnostics_items,
            gate_meta_items=gate_meta_items,
            evidence=evidence,
        )

    entries = store.load_run_index()
    if not entries:
        return "No runs found."
    return _stats_table(entries, labels_by_run, style)


def _resolve_summary(repo_root: Path, ref: str) -> dict[str, Any]:
    store = GovernorStore(repo_root)
    run_id = store.resolve_run_ref(ref)
    return store.load_summary(run_id)


def compare(repo_root: Path, x: str, y: str) -> str:
    """Compare two summaries by labels or run ids."""
    left = _resolve_summary(repo_root, x)
    right = _resolve_summary(repo_root, y)

    def _at(payload: dict[str, Any], path: list[str]) -> Any:
        current: Any = payload
        for key in path:
            if not isinstance(current, dict):
                raise RuntimeError(f"Invalid summary structure at {'.'.join(path)}")
            current = current.get(key)
        return current

    def delta(path: list[str]) -> int:
        left_value = _at(left, path)
        right_value = _at(right, path)
        return int(right_value) - int(left_value)

    lines = [
        f"compare: {left['run_id']} -> {right['run_id']}",
        f"errors_delta: {delta(['counts', 'errors'])}",
        f"warnings_delta: {delta(['counts', 'warnings'])}",
        f"info_delta: {delta(['counts', 'info'])}",
        f"gates_pass_delta: {delta(['gates', 'pass'])}",
        f"gates_fail_delta: {delta(['gates', 'fail'])}",
        ("lines_added_delta: " f"{delta(['budgets', 'actual', 'lines_added'])}"),
        ("lines_deleted_delta: " f"{delta(['budgets', 'actual', 'lines_deleted'])}"),
        ("files_changed_delta: " f"{delta(['budgets', 'actual', 'files_changed'])}"),
    ]

    left_coverage = (left.get("coverage") or {}).get("percent") if isinstance(left, dict) else None
    right_coverage = (
        (right.get("coverage") or {}).get("percent") if isinstance(right, dict) else None
    )
    if left_coverage is not None and right_coverage is not None:
        lines.append(f"coverage_delta: {float(right_coverage) - float(left_coverage):.2f}")

    return "\n".join(lines)
