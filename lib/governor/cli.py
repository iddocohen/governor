from __future__ import annotations

import argparse
import dataclasses
import json
import os
import platform
import subprocess
import sys
from dataclasses import asdict
from typing import Any

from governor.config import ConfigError, load_config
from governor.diagnostics.engine import (
    DiagnosticsContext,
    collect_diagnostics,
    diagnostics_fatal,
    diagnostics_summary_line,
    limit_diagnostics,
)
from governor.diagnostics.model import Diagnostic
from governor.diff import compute_diff
from governor.evidence import EvidenceInputs, GateResult, write_evidence
from governor.gates import GateError, run_gates
from governor.intent import IntentError, resolve_intent, resolve_profile
from governor.outputs import OutputStore
from governor.render import TemplateError, render_template, validate_template_policy
from governor.scope import filter_diff
from governor.tasks import TaskParseError, load_task


class GovernorError(RuntimeError):
    """Raised for Governor runtime errors."""


def _first_present(primary: str | None, fallback: str | None) -> str | None:
    if primary:
        return primary
    return fallback


def _event_payload_shas(event_path: str | None) -> tuple[str | None, str | None]:
    if not event_path or not os.path.exists(event_path):
        return None, None
    try:
        with open(event_path, encoding="utf-8") as f:
            payload = json.load(f)
    except Exception:
        return None, None
    pr = payload.get("pull_request") or {}
    base_sha = pr.get("base", {}).get("sha")
    head_sha = pr.get("head", {}).get("sha")
    return base_sha, head_sha


def _resolve_shas(base: str | None, head: str | None) -> tuple[str, str]:
    base_sha = _first_present(base, os.environ.get("GITHUB_BASE_SHA"))
    head_sha = _first_present(head, os.environ.get("GITHUB_HEAD_SHA"))
    if base_sha and head_sha:
        return base_sha, head_sha
    event_base, event_head = _event_payload_shas(os.environ.get("GITHUB_EVENT_PATH"))
    if not base_sha:
        base_sha = event_base
    if not head_sha:
        head_sha = event_head
    if not base_sha or not head_sha:
        raise GovernorError(
            "Base and head SHAs are required. Provide --base-sha/--head-sha or set GitHub env vars."
        )
    return base_sha, head_sha


def _tool_version(cmd: list[str]) -> str:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        return "missing"
    output = proc.stdout.strip() or proc.stderr.strip()
    return output.split("\n", 1)[0]


def _environment_summary() -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "tools": {
            "ruff": _tool_version(["ruff", "--version"]),
            "black": _tool_version(["black", "--version"]),
            "pytest": _tool_version(["pytest", "--version"]),
        },
    }


def _annotation_line(diag: Diagnostic) -> str:
    level = "notice"
    if diag.severity == "warn":
        level = "warning"
    if diag.severity == "error":
        level = "error"
    location = ""
    if diag.location:
        line = diag.location.line or 1
        column = diag.location.column or 1
        location = f"file={diag.location.path},line={line},col={column}"
    message = f"[{diag.code}] {diag.message}"
    if diag.fix:
        message = f"{message} ({diag.fix})"
    return f"::{level} {location}::{message}".strip()


def _emit_annotations(diagnostics: list[Diagnostic]) -> None:
    for diag in diagnostics:
        print(_annotation_line(diag))


def _write_sarif(diagnostics: list[Diagnostic], path: str) -> None:
    if not path:
        return
    rules = {}
    results = []
    for diag in diagnostics:
        rules.setdefault(
            diag.code,
            {
                "id": diag.code,
                "name": diag.code,
                "shortDescription": {"text": diag.message},
                "fullDescription": {"text": diag.fix or diag.message},
            },
        )
        result = {
            "ruleId": diag.code,
            "level": "warning" if diag.severity == "warn" else diag.severity,
            "message": {"text": diag.message},
        }
        if diag.location:
            result["locations"] = [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": diag.location.path},
                        "region": {
                            "startLine": diag.location.line or 1,
                            "startColumn": diag.location.column or 1,
                        },
                    }
                }
            ]
        results.append(result)

    sarif = {
        "version": "2.1.0",
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "Governor",
                        "rules": list(rules.values()),
                    }
                },
                "results": results,
            }
        ],
    }
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sarif, f, indent=2)


def _render_templates(
    task, outputs: OutputStore, template_policy: dict[str, Any]
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    context = {"outputs": outputs.outputs}
    for template in [task.body, *task.acceptance_criteria]:
        rendered, event = render_template(template, context, template_policy)
        events.append(asdict(event))
        _ = rendered
    return events


def _decision_from_gates(gates: list[GateResult]) -> str:
    for result in gates:
        if result.status == "fail":
            return "fail"
    return "pass"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Deterministic Governor")
    parser.add_argument("--task", required=True, help="Task markdown file")
    parser.add_argument("--base-sha", help="Base commit SHA")
    parser.add_argument("--head-sha", help="Head commit SHA")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    parser.add_argument("--config", default="governor.intent.yaml", help="Intent YAML config")
    args = parser.parse_args(argv)

    try:
        base_sha, head_sha = _resolve_shas(args.base_sha, args.head_sha)
        config = load_config(args.config)
        task = load_task(args.task)
        intent = resolve_intent(config, task.intent)
        if task.diagnostics_profile:
            if task.diagnostics_profile not in config.diagnostics_profiles:
                raise GovernorError(
                    "Diagnostics profile '{name}' not defined in configuration.".format(
                        name=task.diagnostics_profile
                    )
                )
            intent = dataclasses.replace(intent, diagnostics_profile=task.diagnostics_profile)
        profile = resolve_profile(config, intent.diagnostics_profile)

        ok, message = validate_template_policy(config.template_safety)
        if not ok:
            raise GovernorError(message)

        diff = compute_diff(base_sha, head_sha, repo_root=args.repo_root)
        scoped_diff = filter_diff(diff, intent.scope_include, intent.scope_exclude)

        outputs = OutputStore.load(config.paths.outputs_path)
        outputs.save()
        template_events = _render_templates(task, outputs, config.template_safety)

        diagnostics, summary, risk_signals, refactor_like = collect_diagnostics(
            DiagnosticsContext(
                repo_root=args.repo_root,
                base_sha=base_sha,
                head_sha=head_sha,
                diff=scoped_diff,
                config=config,
                intent=intent,
            )
        )

        display_diagnostics, truncated = limit_diagnostics(diagnostics, profile.data)
        print(diagnostics_summary_line(summary))
        if truncated:
            print("Diagnostics output truncated per category; see evidence for full list.")
        if os.environ.get("GITHUB_ACTIONS"):
            _emit_annotations(display_diagnostics)

        env = dict(os.environ)
        env.update(config.env)
        gate_results = run_gates(
            intent.gates,
            config.gates,
            args.repo_root,
            env,
            scoped_diff,
            intent,
            config,
            base_sha=base_sha,
            head_sha=head_sha,
        )

        decision = _decision_from_gates(gate_results)
        if task.diagnostics_enforce and (summary.errors or summary.warnings):
            decision = "fail"
        if diagnostics_fatal(diagnostics, intent, profile.data):
            decision = "fail"

        _write_sarif(display_diagnostics, config.paths.sarif_path)

        diff_summary = {
            "files_changed": scoped_diff.changed_files,
            "lines_added": scoped_diff.total_added,
            "lines_removed": scoped_diff.total_removed,
            "file_stats": scoped_diff.file_stats,
        }

        evidence_path = write_evidence(
            EvidenceInputs(
                task=task,
                intent_id=intent.intent_id,
                profile_name=profile.name,
                base_sha=base_sha,
                head_sha=head_sha,
                env=_environment_summary(),
                diff_summary=diff_summary,
                gates=gate_results,
                diagnostics=diagnostics,
                diagnostics_summary=summary,
                templates=template_events,
                risk_signals=risk_signals,
                refactor_like=refactor_like,
                artifacts={
                    "sarif": config.paths.sarif_path,
                    "outputs": config.paths.outputs_path,
                },
            ),
            config.paths.evidence_dir,
        )

        print(f"Evidence: {evidence_path}")
        return 0 if decision == "pass" else 1
    except (
        GovernorError,
        ConfigError,
        TaskParseError,
        IntentError,
        GateError,
        TemplateError,
    ) as exc:
        print(f"Governor error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
