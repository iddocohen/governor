from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any

from .config import load_config
from .diff import compute_diff
from .evidence import new_run_id, write_evidence
from .gates import run_gates
from .outputs import OutputStore
from .policy import evaluate_policy
from .render import TemplateError, render_template
from .tasks import TaskParseError, load_task_for_path


class GovernorError(RuntimeError):
    """Raised for Governor runtime errors."""


def _resolve_shas(base: str | None, head: str | None) -> tuple[str, str]:
    """Resolve base/head SHAs from args or GitHub env; raise if missing."""
    base_sha = base or os.environ.get("GITHUB_BASE_SHA")
    head_sha = head or os.environ.get("GITHUB_HEAD_SHA")
    if not base_sha or not head_sha:
        event_path = os.environ.get("GITHUB_EVENT_PATH")
        if event_path and os.path.exists(event_path):
            try:
                with open(event_path, encoding="utf-8") as f:
                    payload = json.load(f)
                pr = payload.get("pull_request") or {}
                base_sha = base_sha or pr.get("base", {}).get("sha")
                head_sha = head_sha or pr.get("head", {}).get("sha")
            except Exception:
                pass
    if not base_sha or not head_sha:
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


def run_governor(
    task_path: str,
    base_sha: str | None,
    head_sha: str | None,
    repo_root: str,
    render_only: bool,
) -> int:
    """Run Governor end-to-end for a task."""
    try:
        task, config, outputs, run_id, render_events, context = _prepare_run(task_path, repo_root)

        _render_texts([task.body], context, render_events)
        _render_texts(task.acceptance_criteria, context, render_events)

        if render_only:
            return 0

        base_sha, head_sha = _resolve_shas(base_sha, head_sha)
        os.environ["GOV_BASE_SHA"] = base_sha
        os.environ["GOV_HEAD_SHA"] = head_sha

        diff = compute_diff(base_sha, head_sha, repo_root=repo_root)
        policy = evaluate_policy(task, diff, config, repo_root=repo_root)
        gate_results, gates_passed = _maybe_run_gates(
            policy, task, config, repo_root, optional_gates=task.optional_gates
        )

        rendered_outputs = _render_outputs(task, context, render_events)
        _persist_outputs(outputs, run_id, task.task_id, rendered_outputs)

        evidence_path = write_evidence(
            task=task,
            diff=diff,
            policy=policy,
            gates=gate_results,
            render_events=render_events,
            outputs_path=outputs.path,
            run_id=run_id,
            retention=config.evidence_retention,
        )

        overall_passed = policy.passed and gates_passed
        if not overall_passed:
            print(f"Governor failed. Evidence: {evidence_path}")
            return 1
        print(f"Governor passed. Evidence: {evidence_path}")
        return 0
    except (GovernorError, TaskParseError, TemplateError) as exc:
        print(f"Governor error: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
