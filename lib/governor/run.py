from __future__ import annotations

import argparse
import json
import os
import sys
import time
from typing import Any

from .config import ConfigError, load_config
from .diff import compute_diff
from .evidence import EvidenceInputs, GateResult, write_evidence
from .intent import IntentError, load_intent
from .outputs import OutputStore
from .policy import evaluate_policies
from .render import TemplateError, render_template
from .scope import filter_diff
from .tasks import TaskParseError, load_task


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


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = {}
    for key, value in base.items():
        if isinstance(value, dict):
            merged[key] = dict(value)
        else:
            merged[key] = value
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _render_items(items: list[str], context: dict[str, Any], policy: dict[str, Any]) -> None:
    for text in items:
        render_template(text, context, policy)


def _import_gate(cmd: str):
    module_name, _, func_name = cmd.partition(":")
    if not module_name or not func_name:
        raise GovernorError(f"Invalid python gate cmd: {cmd}")
    module = __import__(module_name, fromlist=[func_name])
    func = getattr(module, func_name, None)
    if not callable(func):
        raise GovernorError(f"Python gate callable not found: {cmd}")
    return func


def _run_shell_gate(cmd: str, repo_root: str, env: dict[str, str]) -> tuple[int, str, str]:
    import subprocess

    proc = subprocess.run(
        cmd,
        shell=True,
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _tail(text: str, limit: int = 1000) -> str:
    if text is None:
        return ""
    if len(text) <= limit:
        return text
    return text[-limit:]


def _run_gates(
    required: list[str],
    gates: dict[str, Any],
    repo_root: str,
    env: dict[str, str],
    diff,
    policies: dict[str, Any],
    skip: bool,
) -> list[GateResult]:
    results: list[GateResult] = []
    for name in required:
        if name not in gates:
            raise GovernorError(f"Gate '{name}' not defined in profile")
        gate = gates[name]
        kind = gate.kind
        cmd = gate.cmd
        if skip:
            results.append(
                GateResult(
                    name=name,
                    kind=kind,
                    cmd=cmd,
                    status="skip",
                    duration_ms=0,
                    stdout_tail="",
                    stderr_tail="",
                )
            )
            continue
        start = time.perf_counter()
        stdout = ""
        stderr = ""
        status = "pass"
        if kind == "shell":
            exit_code, stdout, stderr = _run_shell_gate(cmd, repo_root, env)
            if exit_code != 0:
                status = "fail"
        elif kind == "python":
            try:
                func = _import_gate(cmd)
                ok, message = func(repo_root=repo_root, diff=diff, policies=policies)
                stdout = message or ""
                status = "pass" if ok else "fail"
            except Exception as exc:  # pragma: no cover - defensive
                stderr = str(exc)
                status = "fail"
        else:
            raise GovernorError(f"Unknown gate kind: {kind}")
        duration_ms = int((time.perf_counter() - start) * 1000)
        results.append(
            GateResult(
                name=name,
                kind=kind,
                cmd=cmd,
                status=status,
                duration_ms=duration_ms,
                stdout_tail=_tail(stdout),
                stderr_tail=_tail(stderr),
            )
        )
        if status == "fail":
            break
    return results


def run_governor(task_path: str, base_sha: str | None, head_sha: str | None, repo_root: str) -> int:
    """Run Governor with the new intent/profile architecture."""
    base_sha, head_sha = _resolve_shas(base_sha, head_sha)
    task = load_task(task_path)
    intent = load_intent(task.intent, repo_root=repo_root)
    config = load_config(os.path.join(repo_root, "governor.yaml"))
    if intent.profile not in config.profiles:
        raise GovernorError(f"Profile not found: {intent.profile}")
    profile = config.profiles[intent.profile]

    policies = _deep_merge(profile.policies, intent.overrides)

    outputs = OutputStore.load()
    context = {"outputs": outputs.outputs}
    _render_items([task.body], context, policies.get("template_safety", {}))
    _render_items(task.acceptance_criteria, context, policies.get("template_safety", {}))

    diff = compute_diff(base_sha, head_sha, repo_root=repo_root)
    scoped_diff = filter_diff(diff, intent.scope_include, intent.scope_exclude)

    policy_passed, policy_errors, policy_warnings = evaluate_policies(
        scoped_diff, repo_root, policies
    )
    if policy_errors:
        print("Policy failures:")
        for issue in policy_errors:
            print(f"- {issue}")
    if policy_warnings:
        print("Policy warnings:")
        for issue in policy_warnings:
            print(f"- {issue}")

    env = dict(os.environ)
    env.update(profile.env)

    gate_results = _run_gates(
        intent.require,
        profile.gates,
        repo_root,
        env,
        scoped_diff,
        policies,
        skip=not policy_passed,
    )

    decision = "pass"
    if not policy_passed:
        decision = "fail"
    else:
        for result in gate_results:
            if result.status == "fail":
                decision = "fail"
                break

    evidence_inputs = EvidenceInputs(
        task=task,
        profile=profile.name,
        base_sha=base_sha,
        head_sha=head_sha,
        scope_include=intent.scope_include,
        scope_exclude=intent.scope_exclude,
        policies=policies,
        required_gates=intent.require,
        gate_results=gate_results,
    )
    evidence_path = write_evidence(evidence_inputs, decision)

    if decision != "pass":
        print(f"Governor failed. Evidence: {evidence_path}")
        return 1
    print(f"Governor passed. Evidence: {evidence_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agentic PR Governor")
    parser.add_argument("--task", required=True, help="Path to task markdown file")
    parser.add_argument("--base-sha", help="Base commit SHA")
    parser.add_argument("--head-sha", help="Head commit SHA")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    args = parser.parse_args(argv)

    try:
        return run_governor(
            task_path=args.task,
            base_sha=args.base_sha,
            head_sha=args.head_sha,
            repo_root=args.repo_root,
        )
    except (GovernorError, TaskParseError, IntentError, ConfigError, TemplateError) as exc:
        print(f"Governor error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
