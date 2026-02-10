from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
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
from .utils import tail_text


class GovernorError(RuntimeError):
    """Raised for Governor runtime errors."""


def _first_present(primary: str | None, fallback: str | None) -> str | None:
    """Return primary if present, otherwise fallback."""
    if primary:
        return primary
    return fallback


def _event_payload_shas(event_path: str | None) -> tuple[str | None, str | None]:
    """Extract base/head SHAs from a GitHub event payload."""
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
    """Resolve base/head SHAs from args or GitHub env."""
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
    """Deep-merge override dict into base dict."""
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
    """Render templates for a list of items."""
    for text in items:
        render_template(text, context, policy)


def _import_gate(cmd: str):
    """Import a gate callable from module:function spec."""
    module_name, _, func_name = cmd.partition(":")
    if not module_name or not func_name:
        raise GovernorError(f"Invalid python gate cmd: {cmd}")
    module = __import__(module_name, fromlist=[func_name])
    func = getattr(module, func_name, None)
    if not callable(func):
        raise GovernorError(f"Python gate callable not found: {cmd}")
    return func


def _run_shell_gate(cmd: str, repo_root: str, env: dict[str, str]) -> tuple[int, str, str]:
    """Run a shell gate command and capture output."""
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


def _run_python_gate(
    cmd: str, repo_root: str, diff, policies: dict[str, Any]
) -> tuple[str, str, str]:
    """Run a python gate callable and capture output."""
    stdout = ""
    stderr = ""
    status = "pass"
    try:
        func = _import_gate(cmd)
        ok, message = func(repo_root=repo_root, diff=diff, policies=policies)
        stdout = message or ""
        status = "pass" if ok else "fail"
    except Exception as exc:  # pragma: no cover - defensive
        stderr = str(exc)
        status = "fail"
    return status, stdout, stderr


def _gate_definition(gates: dict[str, Any], name: str):
    """Return the gate definition for a required gate name."""
    if name not in gates:
        raise GovernorError(f"Gate '{name}' not defined in profile")
    return gates[name]


def _skipped_gate_result(name: str, gate) -> GateResult:
    """Build a skipped gate result."""
    return GateResult(
        name=name,
        kind=gate.kind,
        cmd=gate.cmd,
        status="skip",
        duration_ms=0,
        stdout_tail="",
        stderr_tail="",
    )


@dataclass(frozen=True)
class GateContext:
    """Context for executing gates."""

    repo_root: str
    env: dict[str, str]
    diff: Any
    policies: dict[str, Any]


def _execute_gate(
    name: str,
    gate,
    context: GateContext,
) -> GateResult:
    """Execute a gate and return the result."""
    start = time.perf_counter()
    stdout = ""
    stderr = ""
    status = "pass"
    if gate.kind == "shell":
        exit_code, stdout, stderr = _run_shell_gate(gate.cmd, context.repo_root, context.env)
        if exit_code != 0:
            status = "fail"
    elif gate.kind == "python":
        status, stdout, stderr = _run_python_gate(
            gate.cmd,
            context.repo_root,
            context.diff,
            context.policies,
        )
    else:
        raise GovernorError(f"Unknown gate kind: {gate.kind}")
    duration_ms = int((time.perf_counter() - start) * 1000)
    return GateResult(
        name=name,
        kind=gate.kind,
        cmd=gate.cmd,
        status=status,
        duration_ms=duration_ms,
        stdout_tail=tail_text(stdout),
        stderr_tail=tail_text(stderr),
    )


def _run_gates(
    required: list[str],
    gates: dict[str, Any],
    context: GateContext,
    skip: bool,
) -> list[GateResult]:
    """Execute required gates in order."""
    results: list[GateResult] = []
    for name in required:
        gate = _gate_definition(gates, name)
        if skip:
            results.append(_skipped_gate_result(name, gate))
            continue
        result = _execute_gate(name, gate, context)
        results.append(result)
        if result.status == "fail":
            break
    return results


def _load_profile(intent, repo_root: str):
    """Load the profile for an intent."""
    config = load_config(os.path.join(repo_root, "governor.yaml"))
    if intent.profile not in config.profiles:
        raise GovernorError(f"Profile not found: {intent.profile}")
    return config.profiles[intent.profile]


def _render_task_content(task, policies: dict[str, Any]) -> None:
    """Render task content using outputs context."""
    outputs = OutputStore.load()
    context = {"outputs": outputs.outputs}
    template_policy = policies.get("template_safety", {})
    _render_items([task.body], context, template_policy)
    _render_items(task.acceptance_criteria, context, template_policy)


def _policy_summary(
    scoped_diff, repo_root: str, policies: dict[str, Any]
) -> tuple[bool, list[str]]:
    """Evaluate policies and emit summary output."""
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
    return policy_passed, policy_errors


def _profile_env(profile) -> dict[str, str]:
    """Build deterministic environment for gates."""
    env = dict(os.environ)
    env.update(profile.env)
    return env


def _decision_from_results(policy_passed: bool, gate_results: list[GateResult]) -> str:
    """Derive the final decision from policy and gate results."""
    if not policy_passed:
        return "fail"
    for result in gate_results:
        if result.status == "fail":
            return "fail"
    return "pass"


def run_governor(task_path: str, base_sha: str | None, head_sha: str | None, repo_root: str) -> int:
    """Run Governor with the new intent/profile architecture."""
    base_sha, head_sha = _resolve_shas(base_sha, head_sha)
    task = load_task(task_path)
    intent = load_intent(task.intent, repo_root=repo_root)
    profile = _load_profile(intent, repo_root)
    policies = _deep_merge(profile.policies, intent.overrides)

    _render_task_content(task, policies)

    diff = compute_diff(base_sha, head_sha, repo_root=repo_root)
    scoped_diff = filter_diff(diff, intent.scope_include, intent.scope_exclude)

    policy_passed, policy_errors = _policy_summary(scoped_diff, repo_root, policies)
    gate_results = _run_gates(
        intent.require,
        profile.gates,
        GateContext(
            repo_root=repo_root,
            env=_profile_env(profile),
            diff=scoped_diff,
            policies=policies,
        ),
        skip=not policy_passed,
    )

    decision = _decision_from_results(policy_passed, gate_results)
    evidence_path = write_evidence(
        EvidenceInputs(
            task=task,
            profile=profile.name,
            base_sha=base_sha,
            head_sha=head_sha,
            scope_include=intent.scope_include,
            scope_exclude=intent.scope_exclude,
            policies=policies,
            required_gates=intent.require,
            gate_results=gate_results,
        ),
        decision,
    )

    if decision != "pass":
        print(f"Governor failed. Evidence: {evidence_path}")
        return 1
    print(f"Governor passed. Evidence: {evidence_path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Governor."""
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
