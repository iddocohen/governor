"""Run orchestration for Governor v2."""

from __future__ import annotations

import fnmatch
import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from governor.diagnostics.model import Diagnostic, DiagnosticsSummary
from governor.diff import DiffSummary, _parse_changed_lines, _parse_numstat
from governor.scope import path_allowed
from governor.v2.config import merged_policy
from governor.v2.diagnostics import (
    DiagnosticsBundle,
    collect_diagnostics,
    diagnostics_fatal,
    diagnostics_summary_line,
    diagnostics_to_json,
)
from governor.v2.evaluator import EvalError, evaluate_expression
from governor.v2.fs import ensure_dir, write_gzip_json, write_gzip_text, write_json
from governor.v2.module import GateDefinition, ModuleDefinition
from governor.v2.store import GovernorStore


@dataclass(frozen=True)
class GateRunResult:
    """Result for one gate execution."""

    gate_id: str
    status: str
    exit_code: int
    duration_ms: int
    message: str


def _diagnostic_key_from_json(item: dict[str, Any]) -> tuple[Any, ...]:
    location_raw = item.get("location")
    location = location_raw if isinstance(location_raw, dict) else {}
    return (
        str(item.get("code") or ""),
        str(location.get("path") or ""),
        int(location.get("line") or 0),
        int(location.get("column") or 0),
        str(item.get("message") or ""),
    )


def _limit_diagnostics_by_category(diagnostics: list[Diagnostic], limit: int) -> list[Diagnostic]:
    if limit <= 0:
        return diagnostics
    counts: dict[str, int] = {}
    limited: list[Diagnostic] = []
    for diag in diagnostics:
        category = diag.category or "uncategorized"
        count = counts.get(category, 0)
        if count < limit:
            limited.append(diag)
        counts[category] = count + 1
    return limited


def _apply_baseline_new_only(
    diagnostics: DiagnosticsBundle,
    baseline_items: list[dict[str, Any]],
    top_n_per_category: int,
) -> DiagnosticsBundle:
    baseline_keys = {
        _diagnostic_key_from_json(item) for item in baseline_items if isinstance(item, dict)
    }
    filtered = [item for item in diagnostics.diagnostics if item.key() not in baseline_keys]
    summary = DiagnosticsSummary(
        errors=sum(1 for item in filtered if item.severity == "error"),
        warnings=sum(1 for item in filtered if item.severity == "warn"),
        infos=sum(1 for item in filtered if item.severity == "info"),
    )
    display = _limit_diagnostics_by_category(filtered, top_n_per_category)
    return replace(
        diagnostics,
        diagnostics=filtered,
        display_diagnostics=display,
        summary=summary,
    )


def _is_glob(value: str) -> bool:
    return any(token in value for token in ["*", "?", "["])


def _repo_relative(repo_root: Path, value: Path) -> str:
    return value.relative_to(repo_root).as_posix()


def _walk_files(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    if not path.exists():
        return []
    return sorted([item for item in path.rglob("*") if item.is_file()])


def resolve_targets(repo_root: Path, targets: list[str]) -> list[str]:
    """Resolve explicit paths or globs to deterministic repo-relative file paths."""
    requested = targets or ["."]
    resolved: set[str] = set()
    for target in requested:
        if _is_glob(target):
            for match in sorted(repo_root.glob(target)):
                for file_path in _walk_files(match):
                    resolved.add(_repo_relative(repo_root, file_path))
            continue

        path = (repo_root / target).resolve()
        if not str(path).startswith(str(repo_root.resolve())):
            continue
        for file_path in _walk_files(path):
            resolved.add(_repo_relative(repo_root, file_path))
    return sorted(resolved)


def _match_any(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatch(path, pattern) for pattern in patterns)


def apply_scope(paths: list[str], include_globs: list[str], exclude_globs: list[str]) -> list[str]:
    """Apply include/exclude filters with deterministic ordering."""
    return [
        path
        for path in sorted(paths)
        if _match_any(path, include_globs) and not _match_any(path, exclude_globs)
    ]


def _read_text_lines(path: Path) -> list[str]:
    try:
        content = path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    return content.splitlines()


def synthetic_diff(repo_root: Path, paths: list[str]) -> DiffSummary:
    """Build a synthetic diff summary from selected paths."""
    file_stats: dict[str, tuple[int, int]] = {}
    added_lines: dict[str, set[int]] = {}
    removed_lines: dict[str, set[int]] = {}
    total_added = 0

    for rel_path in sorted(paths):
        lines = _read_text_lines(repo_root / rel_path)
        line_count = len(lines)
        file_stats[rel_path] = (line_count, 0)
        added_lines[rel_path] = set(range(1, line_count + 1))
        removed_lines[rel_path] = set()
        total_added += line_count

    return DiffSummary(
        changed_files=sorted(paths),
        total_added=total_added,
        total_removed=0,
        file_stats=file_stats,
        added_lines=added_lines,
        removed_lines=removed_lines,
    )


def _run_git(repo_root: Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )


def _line_count(repo_root: Path, rel_path: str) -> int:
    return len(_read_text_lines(repo_root / rel_path))


def workspace_diff(repo_root: Path, paths: list[str]) -> DiffSummary:
    """Build a diff for working tree changes against HEAD, including untracked files."""
    selected = sorted(set(paths))
    if not selected:
        return DiffSummary(
            changed_files=[],
            total_added=0,
            total_removed=0,
            file_stats={},
            added_lines={},
            removed_lines={},
        )

    head_sha = _git_sha(repo_root, "HEAD")
    if not head_sha:
        return synthetic_diff(repo_root, selected)

    selected_set = set(selected)

    numstat = _run_git(repo_root, ["diff", "--numstat", "HEAD"])
    if numstat.returncode != 0:
        return synthetic_diff(repo_root, selected)
    changed_files, file_stats, total_added, total_removed = _parse_numstat(numstat.stdout)
    changed_files = [path for path in changed_files if path in selected_set]
    file_stats = {path: file_stats[path] for path in changed_files}
    total_added = sum(file_stats[path][0] for path in changed_files)
    total_removed = sum(file_stats[path][1] for path in changed_files)

    patch = _run_git(repo_root, ["diff", "--unified=0", "HEAD"])
    if patch.returncode != 0:
        return synthetic_diff(repo_root, selected)
    added_lines, removed_lines = _parse_changed_lines(patch.stdout)
    added_lines = {path: added_lines.get(path, set()) for path in changed_files}
    removed_lines = {path: removed_lines.get(path, set()) for path in changed_files}

    untracked_proc = _run_git(repo_root, ["ls-files", "--others", "--exclude-standard"])
    if untracked_proc.returncode == 0:
        for rel_path in sorted(
            line.strip() for line in untracked_proc.stdout.splitlines() if line.strip()
        ):
            if rel_path not in selected_set:
                continue
            line_count = _line_count(repo_root, rel_path)
            changed_files.append(rel_path)
            file_stats[rel_path] = (line_count, 0)
            added_lines[rel_path] = set(range(1, line_count + 1))
            removed_lines[rel_path] = set()
            total_added += line_count

    changed_files = sorted(set(changed_files))
    return DiffSummary(
        changed_files=changed_files,
        total_added=total_added,
        total_removed=total_removed,
        file_stats=file_stats,
        added_lines={path: added_lines.get(path, set()) for path in changed_files},
        removed_lines={path: removed_lines.get(path, set()) for path in changed_files},
    )


def _git_sha(repo_root: Path, rev: str) -> str | None:
    proc = subprocess.run(
        ["git", "rev-parse", rev],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        return None
    value = (proc.stdout or "").strip()
    return value or None


def _run_budget_gate(
    policy: dict[str, Any],
    diff: DiffSummary,
) -> tuple[int, str, str, dict[str, Any]]:
    actual = {
        "files_changed": len(diff.changed_files),
        "lines_added": diff.total_added,
        "lines_deleted": diff.total_removed,
    }
    issues: list[str] = []
    checks = [
        ("files_changed", actual["files_changed"], int(policy["max_files_changed"])),
        ("lines_added", actual["lines_added"], int(policy["max_lines_added"])),
        ("lines_deleted", actual["lines_deleted"], int(policy["max_lines_deleted"])),
    ]
    for label, current, limit in checks:
        if limit > 0 and current > limit:
            issues.append(f"{label} {current} > {limit}")

    disallowed_paths = [
        path
        for path in sorted(diff.changed_files)
        if not path_allowed(path, policy["path_allowed"], policy["path_forbidden"])
    ]
    issues.extend([f"path not allowed: {path}" for path in disallowed_paths])

    structured = {
        "actual": actual,
        "limits": {
            "max_files_changed": int(policy["max_files_changed"]),
            "max_lines_added": int(policy["max_lines_added"]),
            "max_lines_deleted": int(policy["max_lines_deleted"]),
        },
        "issues": issues,
    }
    exit_code = 0 if not issues else 1
    message = "budget checks passed" if not issues else "; ".join(issues)
    return exit_code, message, "", structured


def _to_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _profile_settings(module: ModuleDefinition, profile_name: str) -> dict[str, Any]:
    profile = module.diagnostics_profiles.get(profile_name)
    if isinstance(profile, dict):
        return profile
    return {}


def _coverage_include_args(profile_settings: dict[str, Any], repo_root: Path) -> list[str]:
    coverage = profile_settings.get("coverage")
    include = _to_string_list((coverage or {}).get("include") if isinstance(coverage, dict) else [])
    existing = sorted({path for path in include if (repo_root / path).exists()})
    if not existing:
        return ["--cov=."]
    return [f"--cov={path}" for path in existing]


def _pyright_targets(
    profile_settings: dict[str, Any],
    repo_root: Path,
    python_targets: list[str],
) -> list[str]:
    pyright = profile_settings.get("pyright")
    include = _to_string_list((pyright or {}).get("include") if isinstance(pyright, dict) else [])
    configured = sorted({path for path in include if (repo_root / path).exists()})
    if configured:
        return configured
    return sorted(set(python_targets))


def _expand_command(
    command: list[str],
    targets: list[str],
    python_targets: list[str],
    run_dir: Path,
    coverage_include_args: list[str],
    pyright_targets: list[str],
) -> list[str]:
    expanded: list[str] = []
    for token in command:
        if token == "{targets}":
            expanded.extend(targets or ["."])
            continue
        if token == "{python_targets}":
            expanded.extend(python_targets)
            continue
        if token == "{coverage_include_args}":
            expanded.extend(coverage_include_args)
            continue
        if token == "{pyright_targets}":
            expanded.extend(pyright_targets)
            continue
        expanded.append(token.replace("{run_dir}", str(run_dir)))
    return expanded


def _parse_junit(path: Path) -> dict[str, Any]:
    tree = ET.parse(path)
    root = tree.getroot()

    suites = [root]
    if root.tag == "testsuites":
        suites = list(root.findall("testsuite"))

    def _sum_attr(attr: str) -> int:
        total = 0
        for suite in suites:
            try:
                total += int(suite.attrib.get(attr, 0))
            except ValueError:
                total += 0
        return total

    return {
        "tests": {
            "tests": _sum_attr("tests"),
            "failures": _sum_attr("failures"),
            "errors": _sum_attr("errors"),
            "skipped": _sum_attr("skipped"),
            "time": float(sum(float(suite.attrib.get("time", 0.0)) for suite in suites)),
        }
    }


def _structured_payload(
    gate: GateDefinition,
    *,
    stdout: str,
    run_dir: Path,
) -> dict[str, Any] | None:
    output = gate.structured_output or {}
    format_name = str(output.get("format") or "").strip()
    source = str(output.get("source") or "stdout")
    if not format_name:
        return None

    text: str | None = None
    if source == "stdout":
        text = stdout
    elif source == "file":
        path_token = str(output.get("path") or "")
        if not path_token:
            return None
        file_path = Path(path_token.replace("{run_dir}", str(run_dir)))
        if not file_path.exists():
            return None
        text = file_path.read_text(encoding="utf-8")
    elif source == "inline":
        return None

    if text is None:
        return None

    if format_name in {"json", "sarif"}:
        if not text.strip():
            return None
        return json.loads(text)
    if format_name == "junit":
        path_token = str(output.get("path") or "")
        file_path = Path(path_token.replace("{run_dir}", str(run_dir)))
        if not file_path.exists():
            return None
        return _parse_junit(file_path)
    return None


def _run_shell_gate(
    gate: GateDefinition,
    *,
    repo_root: Path,
    targets: list[str],
    python_targets: list[str],
    run_dir: Path,
    profile_settings: dict[str, Any],
) -> tuple[int, str, str, dict[str, Any] | None, list[str]]:
    coverage_include_args = _coverage_include_args(profile_settings, repo_root)
    pyright_targets = _pyright_targets(profile_settings, repo_root, python_targets)

    if "{python_targets}" in gate.command and not python_targets:
        return 0, "[]", "", None, ["skip:no-python-targets"]
    if "{pyright_targets}" in gate.command and not pyright_targets:
        return 0, "[]", "", None, ["skip:no-pyright-targets"]

    cmd = _expand_command(
        gate.command,
        targets,
        python_targets,
        run_dir,
        coverage_include_args,
        pyright_targets,
    )
    cmd = _resolve_command(cmd, repo_root)
    env = {**os.environ, "PYTHONHASHSEED": "0", "TZ": "UTC", "LC_ALL": "C.UTF-8"}
    venv_bin = repo_root / ".venv" / "bin"
    if venv_bin.exists():
        env["PATH"] = f"{venv_bin}{os.pathsep}{env.get('PATH', '')}"
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    structured = _structured_payload(gate, stdout=proc.stdout or "", run_dir=run_dir)
    return proc.returncode, proc.stdout or "", proc.stderr or "", structured, cmd


def _run_coverage_gate(
    *,
    run_dir: Path,
    profile_settings: dict[str, Any],
    baseline_coverage_percent: float | None,
) -> tuple[int, str, str, dict[str, Any]]:
    coverage_file = run_dir / "coverage.json"
    if not coverage_file.exists():
        structured = {
            "mode": "min",
            "threshold": 0.0,
            "percent": None,
            "passed": False,
            "reason": "coverage file missing",
        }
        return 1, json.dumps(structured, sort_keys=True), "", structured

    try:
        payload = json.loads(coverage_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        structured = {
            "mode": "min",
            "threshold": 0.0,
            "percent": None,
            "passed": False,
            "reason": "invalid coverage json",
        }
        return 1, json.dumps(structured, sort_keys=True), "", structured
    totals = payload.get("totals")
    if not isinstance(totals, dict):
        totals = {}
    percent = _to_float(totals.get("percent_covered"), default=0.0)

    coverage = profile_settings.get("coverage")
    coverage_settings = coverage if isinstance(coverage, dict) else {}
    mode = str(coverage_settings.get("mode") or "min")
    threshold = _to_float(coverage_settings.get("threshold"), default=0.0)
    allow_drop = _to_float(coverage_settings.get("allow_drop"), default=0.0)
    baseline_percent = _to_float(coverage_settings.get("baseline_percent"), default=threshold)

    if mode == "off":
        passed = True
        reason = "coverage check disabled"
    elif mode == "min":
        passed = percent >= threshold
        reason = f"coverage {percent:.2f}% >= {threshold:.2f}%"
    elif mode == "no_decrease":
        if baseline_coverage_percent is None:
            passed = False
            reason = "baseline coverage missing for no_decrease mode"
        else:
            passed = (percent + allow_drop) >= baseline_coverage_percent
            reason = (
                f"coverage {percent:.2f}% + {allow_drop:.2f}% >= "
                f"{baseline_coverage_percent:.2f}% baseline"
            )
    else:
        passed = False
        reason = f"unsupported coverage mode '{mode}'"

    structured = {
        "mode": mode,
        "threshold": threshold,
        "allow_drop": allow_drop,
        "baseline_percent": (
            baseline_coverage_percent
            if baseline_coverage_percent is not None
            else baseline_percent
        ),
        "percent": percent,
        "passed": passed,
        "reason": reason,
    }
    exit_code = 0 if passed else 1
    return exit_code, json.dumps(structured, sort_keys=True), "", structured


def _resolve_command(cmd: list[str], repo_root: Path) -> list[str]:
    if not cmd:
        return cmd
    executable = cmd[0]
    if os.path.sep in executable:
        return cmd
    venv_exec = repo_root / ".venv" / "bin" / executable
    if venv_exec.exists():
        return [str(venv_exec), *cmd[1:]]
    if shutil.which(executable):
        return cmd
    if executable in {"ruff", "pytest", "pyright"}:
        return [sys.executable, "-m", executable, *cmd[1:]]
    return cmd


def _run_gate(
    gate: GateDefinition,
    *,
    repo_root: Path,
    targets: list[str],
    python_targets: list[str],
    run_dir: Path,
    policy: dict[str, Any],
    diff: DiffSummary,
    profile_settings: dict[str, Any],
    baseline_coverage_percent: float | None,
) -> tuple[GateRunResult, dict[str, Any] | None, str, str, list[str]]:
    start = time.perf_counter()

    if gate.kind == "python" and gate.runner == "budget":
        exit_code, stdout, stderr, structured = _run_budget_gate(policy, diff)
        cmd = ["runner:budget"]
    elif gate.kind == "python" and gate.runner == "coverage":
        exit_code, stdout, stderr, structured = _run_coverage_gate(
            run_dir=run_dir,
            profile_settings=profile_settings,
            baseline_coverage_percent=baseline_coverage_percent,
        )
        cmd = ["runner:coverage"]
    elif gate.kind == "shell":
        exit_code, stdout, stderr, structured, cmd = _run_shell_gate(
            gate,
            repo_root=repo_root,
            targets=targets,
            python_targets=python_targets,
            run_dir=run_dir,
            profile_settings=profile_settings,
        )
    else:
        raise RuntimeError(f"Unsupported gate definition: {gate.gate_id}")

    status = "pass" if exit_code == 0 else "fail"
    message = stdout.strip() or stderr.strip()

    if gate.pass_when:
        expression = str(gate.pass_when.get("expression") or "")
        if expression and structured is not None:
            missing = str(gate.pass_when.get("missing") or "false")
            try:
                eval_result = evaluate_expression(structured, expression, missing=missing)
                status = "pass" if (eval_result.ok and exit_code == 0) else "fail"
                if not eval_result.ok and not message:
                    message = f"Expression failed: {expression}"
            except EvalError as exc:
                status = "fail"
                if not message:
                    message = str(exc)

    duration_ms = int((time.perf_counter() - start) * 1000)
    result = GateRunResult(
        gate_id=gate.gate_id,
        status=status,
        exit_code=exit_code,
        duration_ms=duration_ms,
        message=message,
    )
    return result, structured, stdout, stderr, cmd


def _run_gates(
    *,
    module: ModuleDefinition,
    gate_order: list[str],
    repo_root: Path,
    targets: list[str],
    python_targets: list[str],
    run_dir: Path,
    policy: dict[str, Any],
    diff: DiffSummary,
    profile_settings: dict[str, Any] | None = None,
    baseline_coverage_percent: float | None = None,
) -> tuple[list[GateRunResult], dict[str, dict[str, Any]], dict[str, str]]:
    results: list[GateRunResult] = []
    metadata: dict[str, dict[str, Any]] = {}
    raw_outputs: dict[str, str] = {}
    profile = profile_settings or {}

    selected_gate_ids = gate_order or sorted(module.gates)
    for gate_id in selected_gate_ids:
        gate = module.gates.get(gate_id)
        if gate is None:
            raise RuntimeError(f"Gate '{gate_id}' not found in module")

        result, structured, stdout, stderr, cmd = _run_gate(
            gate,
            repo_root=repo_root,
            targets=targets,
            python_targets=python_targets,
            run_dir=run_dir,
            policy=policy,
            diff=diff,
            profile_settings=profile,
            baseline_coverage_percent=baseline_coverage_percent,
        )
        results.append(result)
        metadata[gate_id] = {
            "schema_version": 2,
            "gate_id": gate_id,
            "status": result.status,
            "exit_code": result.exit_code,
            "duration_ms": result.duration_ms,
            "cmd": cmd,
            "cwd": str(repo_root),
        }
        if structured is not None:
            metadata[gate_id]["structured"] = structured
        raw_outputs[gate_id] = f"STDOUT:\n{stdout}\n\nSTDERR:\n{stderr}\n"

    return results, metadata, raw_outputs


def _write_gate_artifacts(
    run_dir: Path,
    metadata: dict[str, dict[str, Any]],
    raw_outputs: dict[str, str],
) -> None:
    gates_dir = run_dir / "gates"
    ensure_dir(gates_dir)
    for gate_id in sorted(metadata):
        meta = dict(metadata[gate_id])
        structured = meta.pop("structured", None)
        write_json(gates_dir / f"{gate_id}.meta.json", meta)
        if structured is not None:
            write_gzip_json(gates_dir / f"{gate_id}.json.gz", structured)
        write_gzip_text(gates_dir / f"{gate_id}.out.gz", raw_outputs.get(gate_id, ""))


def _summary_payload(
    *,
    run_id: str,
    policy: dict[str, Any],
    targets: list[str],
    gate_results: list[GateRunResult],
    gate_metadata: dict[str, dict[str, Any]],
    diagnostics: DiagnosticsBundle,
    diff: DiffSummary,
    decision: str,
    baseline_run_id: str | None,
) -> dict[str, Any]:
    pass_count = sum(1 for item in gate_results if item.status == "pass")
    fail_count = sum(1 for item in gate_results if item.status == "fail")

    payload = {
        "schema_version": 2,
        "run_id": run_id,
        "baseline_run_id": baseline_run_id,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "module_name": policy["module_name"],
        "diagnostics_profile": policy["diagnostics_profile"],
        "decision": decision,
        "targets": targets,
        "counts": {
            "errors": diagnostics.summary.errors,
            "warnings": diagnostics.summary.warnings,
            "info": diagnostics.summary.infos,
        },
        "gates": {
            "pass": pass_count,
            "fail": fail_count,
            "results": [
                {
                    "gate_id": item.gate_id,
                    "status": item.status,
                    "exit_code": item.exit_code,
                    "duration_ms": item.duration_ms,
                }
                for item in gate_results
            ],
        },
        "budgets": {
            "max_files_changed": policy["max_files_changed"],
            "max_lines_added": policy["max_lines_added"],
            "max_lines_deleted": policy["max_lines_deleted"],
            "actual": {
                "files_changed": len(diff.changed_files),
                "lines_added": diff.total_added,
                "lines_deleted": diff.total_removed,
            },
        },
    }
    coverage = (gate_metadata.get("coverage") or {}).get("structured")
    if isinstance(coverage, dict):
        percent = coverage.get("percent")
        normalized = _to_float(percent, default=-1.0)
        if normalized < 0:
            normalized = None
        if normalized is not None:
            payload["coverage"] = {
                "percent": normalized,
                "mode": str(coverage.get("mode") or "min"),
                "threshold": _to_float(coverage.get("threshold"), default=0.0),
                "passed": bool(coverage.get("passed", False)),
            }
    return payload


def _index_entry(summary: dict[str, Any]) -> dict[str, Any]:
    entry = {
        "schema_version": summary["schema_version"],
        "run_id": summary["run_id"],
        "baseline_run_id": summary.get("baseline_run_id"),
        "timestamp_utc": summary["timestamp_utc"],
        "module_name": summary["module_name"],
        "diagnostics_profile": summary["diagnostics_profile"],
        "decision": summary["decision"],
        "errors": summary["counts"]["errors"],
        "warnings": summary["counts"]["warnings"],
        "info": summary["counts"]["info"],
        "gates_pass": summary["gates"]["pass"],
        "gates_fail": summary["gates"]["fail"],
    }
    coverage = summary.get("coverage")
    if isinstance(coverage, dict) and coverage.get("percent") is not None:
        entry["coverage_percent"] = float(coverage["percent"])
    return entry


def run(
    *,
    repo_root: Path,
    store: GovernorStore,
    config: dict[str, Any],
    module: ModuleDefinition,
    targets: list[str],
    baseline_run_id: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Execute one Governor v2 run and persist artifacts."""
    policy = merged_policy(config)
    profile_settings = _profile_settings(module, policy["diagnostics_profile"])
    selected = apply_scope(
        resolve_targets(repo_root, targets),
        policy["include_globs"],
        policy["exclude_globs"],
    )
    diff = workspace_diff(repo_root, selected)
    python_targets = [path for path in selected if path.endswith(".py")]

    run_id = store.run_id()
    temp_dir, final_dir = store.create_run_dir(run_id)

    try:
        baseline_summary: dict[str, Any] = {}
        baseline_evidence: dict[str, Any] = {}
        baseline_diagnostics_items: list[dict[str, Any]] = []
        baseline_coverage_percent: float | None = None
        if baseline_run_id:
            baseline_summary = store.load_summary(baseline_run_id)
            baseline_evidence = store.load_evidence(baseline_run_id)
            baseline_diagnostics_items = store.load_diagnostics(baseline_run_id)
            coverage = baseline_summary.get("coverage")
            if isinstance(coverage, dict):
                baseline_coverage_percent = _to_float(coverage.get("percent"), default=-1.0)
                if baseline_coverage_percent is not None and baseline_coverage_percent < 0:
                    baseline_coverage_percent = None

        gate_results, gate_metadata, raw_outputs = _run_gates(
            module=module,
            gate_order=policy["gate_order"],
            repo_root=repo_root,
            targets=selected,
            python_targets=python_targets,
            run_dir=temp_dir,
            policy=policy,
            diff=diff,
            profile_settings=profile_settings,
            baseline_coverage_percent=baseline_coverage_percent,
        )

        head_sha = _git_sha(repo_root, "HEAD") or ""
        baseline_head_sha = str(baseline_evidence.get("head_sha") or "")
        base_sha = baseline_head_sha or head_sha

        diagnostics = collect_diagnostics(
            module=module,
            repo_root=str(repo_root),
            diff=diff,
            base_sha=base_sha,
            head_sha=head_sha,
            include_globs=policy["include_globs"],
            exclude_globs=policy["exclude_globs"],
            diagnostics_profile=policy["diagnostics_profile"],
            top_n_per_category=int(policy["top_n_per_category"]),
        )
        if baseline_run_id and bool(profile_settings.get("new_only", True)):
            diagnostics = _apply_baseline_new_only(
                diagnostics,
                baseline_diagnostics_items,
                top_n_per_category=int(policy["top_n_per_category"]),
            )

        gate_failure = any(item.status == "fail" for item in gate_results)
        diag_failure = diagnostics_fatal(
            diagnostics.diagnostics,
            module=module,
            diagnostics_profile=policy["diagnostics_profile"],
            fatal_categories=policy["fatal_categories"],
            fatal_codes=policy["fatal_codes"],
        )
        decision = "fail" if gate_failure or diag_failure else "pass"

        summary = _summary_payload(
            run_id=run_id,
            policy=policy,
            targets=selected,
            gate_results=gate_results,
            gate_metadata=gate_metadata,
            diagnostics=diagnostics,
            diff=diff,
            decision=decision,
            baseline_run_id=baseline_run_id,
        )

        evidence = {
            "schema_version": 2,
            "run_id": run_id,
            "baseline_run_id": baseline_run_id,
            "base_sha": base_sha,
            "head_sha": head_sha,
            "targets": selected,
            "policy": policy,
            "diff": {
                "changed_files": diff.changed_files,
                "total_added": diff.total_added,
                "total_removed": diff.total_removed,
                "file_stats": {k: list(v) for k, v in sorted(diff.file_stats.items())},
            },
            "gates": {
                "results": [
                    {
                        "gate_id": item.gate_id,
                        "status": item.status,
                        "exit_code": item.exit_code,
                        "duration_ms": item.duration_ms,
                        "message": item.message,
                    }
                    for item in gate_results
                ]
            },
            "diagnostics": {
                "summary": {
                    "errors": diagnostics.summary.errors,
                    "warnings": diagnostics.summary.warnings,
                    "info": diagnostics.summary.infos,
                },
                "risk_signals": {
                    "total_changed_lines": diagnostics.risk_signals.total_changed_lines,
                    "files_changed": diagnostics.risk_signals.files_changed,
                    "entropy": diagnostics.risk_signals.entropy,
                    "churn_by_file": diagnostics.risk_signals.churn_by_file,
                    "dirs_touched": diagnostics.risk_signals.dirs_touched,
                },
                "refactor_like": diagnostics.refactor_like,
            },
        }

        _write_gate_artifacts(temp_dir, gate_metadata, raw_outputs)
        write_json(temp_dir / "summary.json", summary)
        write_json(temp_dir / "evidence.json", evidence)
        write_json(
            temp_dir / "diagnostics.json", {"items": diagnostics_to_json(diagnostics.diagnostics)}
        )

        store.finalize_run_dir(temp_dir, final_dir)
        store.append_run_summary(_index_entry(summary))

        return summary, diagnostics_summary_line(diagnostics.summary)
    except Exception:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        raise
