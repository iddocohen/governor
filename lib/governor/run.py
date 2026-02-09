from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from typing import Any

from .config import load_config
from .diff import compute_diff
from .evidence import EvidenceInputs, new_run_id, write_evidence
from .gates import run_gates
from .outputs import OutputStore
from .policy import evaluate_policy
from .render import TemplateError, render_template
from .tasks import TaskParseError, load_task_for_path


class GovernorError(RuntimeError):
    """Raised for Governor runtime errors."""


@dataclasses.dataclass
class RunState:
    """State for a Governor execution."""

    task: Any
    config: Any
    outputs: OutputStore
    run_id: str
    render_events: list[dict[str, Any]]
    context: dict[str, Any]
    repo_root: str


def _first_present(primary: str | None, fallback: str | None) -> str | None:
    """Return primary when present, otherwise fallback."""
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
    """Resolve base/head SHAs from args or GitHub env; raise if missing."""
    base_sha = _first_present(base, os.environ.get("GITHUB_BASE_SHA"))
    head_sha = _first_present(head, os.environ.get("GITHUB_HEAD_SHA"))
    if base_sha and head_sha:
        return base_sha, head_sha
    event_base, event_head = _event_payload_shas(os.environ.get("GITHUB_EVENT_PATH"))
    if not base_sha:
        base_sha = event_base
    if not head_sha:
        head_sha = event_head
    if not base_sha:
        raise GovernorError(
            "Base and head SHAs are required. Provide --base-sha/--head-sha or set GitHub env vars."
        )
    if not head_sha:
        raise GovernorError(
            "Base and head SHAs are required. Provide --base-sha/--head-sha or set GitHub env vars."
        )
    return base_sha, head_sha


def _render_texts(
    items: list[str], context: dict[str, Any], events: list[dict[str, Any]]
) -> list[str]:
    """Render templates in a list of strings, recording render events."""
    rendered_items: list[str] = []
    for text in items:
        try:
            rendered, event = render_template(text, context)
            events.append({"template": event.template, "variables": event.variables})
            rendered_items.append(rendered)
        except TemplateError as exc:
            raise GovernorError(str(exc)) from exc
    return rendered_items


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for Governor."""
    parser = argparse.ArgumentParser(description="Agentic PR Governor")
    parser.add_argument("--task", required=True, help="Path to task markdown file")
    parser.add_argument("--base-sha", help="Base commit SHA")
    parser.add_argument("--head-sha", help="Head commit SHA")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    parser.add_argument(
        "--render-only",
        action="store_true",
        help="Render templates using stored outputs without running gates",
    )
    args = parser.parse_args(argv)

    return run_governor(
        task_path=args.task,
        base_sha=args.base_sha,
        head_sha=args.head_sha,
        repo_root=args.repo_root,
        render_only=args.render_only,
    )


def _render_outputs(task, context, render_events) -> dict[str, Any]:
    """Render task outputs and record render events."""
    rendered_outputs: dict[str, Any] = {}
    for key, value in task.outputs.items():
        if isinstance(value, str):
            rendered_value, event = render_template(value, context)
            render_events.append({"template": event.template, "variables": event.variables})
            rendered_outputs[key] = rendered_value
        else:
            rendered_outputs[key] = value
    return rendered_outputs


def _prepare_run(task_path: str, repo_root: str):
    """Load config/task/outputs and prepare render context."""
    config = load_config()
    task = load_task_for_path(task_path, config, repo_root=repo_root)
    outputs = OutputStore.load()
    run_id = new_run_id()
    render_events: list[dict[str, Any]] = []
    context = {"outputs": outputs.outputs}
    return task, config, outputs, run_id, render_events, context


def _maybe_run_gates(policy, task, config, repo_root, optional_gates=None):
    """Run gates only if policy passed."""
    if not policy.passed:
        return [], True
    return run_gates(task.required_gates, config.gates, repo_root, optional=optional_gates)


def _persist_outputs(
    outputs: OutputStore, run_id: str, task_id: str, values: dict[str, Any]
) -> None:
    """Persist outputs with run and task metadata."""
    outputs.set_run_id(run_id)
    outputs.update_task_outputs(task_id, values)
    outputs.save()


def _execute_run(
    state: RunState,
    base_sha: str | None,
    head_sha: str | None,
) -> tuple[bool, str]:
    """Run diff/policy/gates/evidence and return status and evidence path."""
    base_sha, head_sha = _resolve_shas(base_sha, head_sha)
    os.environ["GOV_BASE_SHA"] = base_sha
    os.environ["GOV_HEAD_SHA"] = head_sha
    os.environ["GOV_TASK_ID"] = state.task.task_id

    diff = compute_diff(base_sha, head_sha, repo_root=state.repo_root)
    policy = evaluate_policy(state.task, diff, state.config, repo_root=state.repo_root)
    gate_results, gates_passed = _maybe_run_gates(
        policy,
        state.task,
        state.config,
        state.repo_root,
        optional_gates=state.task.optional_gates,
    )

    rendered_outputs = _render_outputs(state.task, state.context, state.render_events)
    _persist_outputs(state.outputs, state.run_id, state.task.task_id, rendered_outputs)

    evidence_inputs = EvidenceInputs(
        task=state.task,
        diff=diff,
        policy=policy,
        gates=gate_results,
        render_events=state.render_events,
        outputs_path=state.outputs.path,
        run_id=state.run_id,
    )
    evidence_path = write_evidence(
        inputs=evidence_inputs,
        retention=state.config.evidence_retention,
    )

    overall_passed = policy.passed and gates_passed
    return overall_passed, evidence_path


def run_governor(
    task_path: str,
    base_sha: str | None,
    head_sha: str | None,
    repo_root: str,
    render_only: bool,
) -> int:
    """Run Governor end-to-end for a task."""
    exit_code = 1
    try:
        task, config, outputs, run_id, render_events, context = _prepare_run(task_path, repo_root)
        state = RunState(
            task=task,
            config=config,
            outputs=outputs,
            run_id=run_id,
            render_events=render_events,
            context=context,
            repo_root=repo_root,
        )

        _render_texts([task.body], state.context, state.render_events)
        _render_texts(task.acceptance_criteria, state.context, state.render_events)

        if render_only:
            exit_code = 0
        else:
            overall_passed, evidence_path = _execute_run(state, base_sha, head_sha)
            if not overall_passed:
                print(f"Governor failed. Evidence: {evidence_path}")
            else:
                print(f"Governor passed. Evidence: {evidence_path}")
            exit_code = 0 if overall_passed else 1
    except (GovernorError, TaskParseError, TemplateError) as exc:
        print(f"Governor error: {exc}")
        exit_code = 1
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
